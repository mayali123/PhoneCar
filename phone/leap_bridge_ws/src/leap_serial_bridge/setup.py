from glob import glob
from setuptools import setup

setup(name='leap_serial_bridge', version='0.2.0', packages=['leap_serial_bridge'],
      package_data={'leap_serial_bridge': ['protocol_schema.json']},
      data_files=[('share/ament_index/resource_index/packages', ['resource/leap_serial_bridge']),
                  ('share/leap_serial_bridge', ['package.xml', 'README.md']),
                  ('share/leap_serial_bridge/config', glob('config/*.yaml')),
                  ('share/leap_serial_bridge/launch', glob('launch/*.py'))],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='LEAP bridge maintainer', maintainer_email='maintainer@example.com',
      description='LEAP UART telemetry and watchdog-protected velocity bridge', license='Apache-2.0',
      entry_points={'console_scripts': ['serial_bridge = leap_serial_bridge.node:main']})
