from setuptools import setup
setup(name='leap_web_control', version='0.1.0', packages=['leap_web_control'],
      package_data={'leap_web_control': ['static/*']},
      data_files=[('share/ament_index/resource_index/packages', ['resource/leap_web_control']),
                  ('share/leap_web_control', ['package.xml'])],
      install_requires=['setuptools'], zip_safe=False,
      maintainer='LEAP bridge maintainer', maintainer_email='maintainer@example.com',
      description='LAN browser velocity control with ROS 2 watchdogs', license='Apache-2.0',
      entry_points={'console_scripts': ['web_control = leap_web_control.node:main']})
