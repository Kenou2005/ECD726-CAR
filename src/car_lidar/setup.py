from glob import glob
from setuptools import setup

setup(
    name='car_lidar',
    version='0.1.0',
    packages=[],
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/car_lidar']),
        ('share/car_lidar', ['package.xml']),
        ('share/car_lidar/launch', glob('launch/*.launch.py')),
        ('share/car_lidar/config', glob('config/*.yaml')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Kenneth Ou',
    maintainer_email='179653966+Kenou2005@users.noreply.github.com',
    description='Hokuyo UST-10LX Ethernet scans and read-only dashboard viewing',
    license='Apache-2.0',
)
