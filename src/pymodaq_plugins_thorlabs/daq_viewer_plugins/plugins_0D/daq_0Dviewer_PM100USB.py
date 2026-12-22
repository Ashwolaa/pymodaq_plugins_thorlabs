"""
PyMoDAQ plugin for the Thorlabs PM100USB power meter interface (and PM100A/PM100D consoles speaking the same
SCPI dialect over USBTMC), based on the `pymeasure` driver ``ThorlabsPM100USB``.

Unlike the *TLPMPowermeter* plugin, it does not need the Thorlabs TLPM dll, so it works on Linux (and Windows).

Installation
------------
* ``pip install pymeasure pyvisa-py pyusb`` (``pyvisa-py`` is the pure python VISA backend, no NI-VISA needed).
* Linux: the USBTMC device must be accessible to your user. Add a udev rule, for instance in
  ``/etc/udev/rules.d/99-thorlabs-pm100.rules``::

      SUBSYSTEM=="usb", ATTR{idVendor}=="1313", MODE="0666"

  then reload the rules (``sudo udevadm control --reload-rules && sudo udevadm trigger``) and replug the device.
"""
from typing import List

import numpy as np

from pymodaq.utils.data import DataFromPlugins, DataToExport
from pymodaq.control_modules.viewer_utility_classes import DAQ_Viewer_base, comon_parameters, main

from pymeasure.instruments.thorlabs import ThorlabsPM100USB
from pymodaq_plugins_utils.hardware.visa import list_resources


def list_thorlabs_resources() -> List[str]:
    """VISA resources (cached, empty if no backend), Thorlabs USBTMC devices (vendor id 0x1313) first"""
    return sorted(list_resources(), key=lambda res: not res.upper().startswith('USB0::0X1313'))


class DAQ_0DViewer_PM100USB(DAQ_Viewer_base):
    """ Thorlabs PM100USB power meter through the pymeasure driver (VISA/USBTMC)

    Returns the optical power (W) for a power sensor or the energy (J) for an energy sensor.
    """
    _controller_units = 'W'

    params = comon_parameters + [
        {'title': 'VISA resource:', 'name': 'resource', 'type': 'list', 'limits': list_thorlabs_resources()},
        {'title': 'Sensor:', 'name': 'sensor', 'type': 'str', 'value': '', 'readonly': True},
        {'title': 'Wavelength (nm):', 'name': 'wavelength', 'type': 'float', 'value': 532., 'min': 0.,
         'tip': 'Correction wavelength, only settable for sensors that allow it'},
    ]

    def ini_attributes(self):
        self.controller: ThorlabsPM100USB = None
        self._quantity = 'power'

    def ini_detector(self, controller=None):
        """Detector communication initialization

        Parameters
        ----------
        controller: (object)
            custom object of a PyMoDAQ plugin (Slave case). None if only one detector by controller (Master case)

        Returns
        -------
        info: str
        initialized: bool
            False if initialization failed otherwise True
        """
        if self.is_master:
            resource = self.settings['resource']
            if not resource:
                raise ValueError('No VISA resource found/selected, check the connection and the VISA backend')
            self.controller = ThorlabsPM100USB(resource)  # raises OSError if no sensor is connected
        else:
            self.controller = controller

        sensor = self.controller
        self.settings.child('sensor').setValue(f'{sensor.sensor_name} (SN: {sensor.sensor_sn})')

        if sensor.is_power_sensor:
            self._quantity = 'power'
        elif sensor.is_energy_sensor:
            self._quantity = 'energy'
        else:
            raise OSError(f'Sensor {sensor.sensor_name} is neither a power nor an energy sensor')

        wl_param = self.settings.child('wavelength')
        if sensor.wavelength_settable:
            wl_param.setOpts(limits=(sensor.wavelength_min, sensor.wavelength_max), readonly=False)
            self.commit_settings(wl_param)
        else:
            wl_param.setOpts(readonly=True)
            wl_param.setValue(sensor.wavelength)

        info = f'{sensor.sensor_name}: {sensor.sensor_cal_msg}'
        return info, True

    def commit_settings(self, param):
        if param.name() == 'wavelength' and self.controller.wavelength_settable:
            self.controller.wavelength = param.value()
            # the driver clips the value to the sensor range, show what has really been applied
            self.settings.child('wavelength').setValue(self.controller.wavelength)

    def close(self):
        """Terminate the communication protocol"""
        if self.controller is not None and self.is_master:
            self.controller.adapter.close()
        self.controller = None

    def grab_data(self, Naverage=1, **kwargs):
        """Start a new acquisition, the value is averaged over ``Naverage`` readings

        Parameters
        ----------
        Naverage: int
            Number of readings to average
        """
        value = float(np.mean([getattr(self.controller, self._quantity) for _ in range(max(1, int(Naverage)))]))
        if self._quantity == 'power':
            label, units = 'Power (W)', 'W'
        else:
            label, units = 'Energy (J)', 'J'
        self.dte_signal.emit(DataToExport('PM100USB', data=[
            DataFromPlugins(name='PM100USB', data=[np.array([value])], dim='Data0D',
                            labels=[label], units=units)]))

    def stop(self):
        pass


if __name__ == '__main__':
    main(__file__)
