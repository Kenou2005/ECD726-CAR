from glob import glob

from setuptools import find_packages, setup

setup(
    name='car_drive',
    version='0.1.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages', ['resource/car_drive']),
        ('share/car_drive', ['package.xml', 'README.md']),
        ('share/car_drive/launch', glob('launch/*.launch.py')),
        ('share/car_drive/config', glob('config/*.json')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='Waterway',
    maintainer_email='waterway@todo.todo',
    description='Guarded motor and optional steering USB serial VESC integration.',
    license='Apache-2.0',
    extras_require={'test': ['pytest']},
    entry_points={'console_scripts': [
        'drive_node = car_drive.drive_node:main',
        'steering_node = car_drive.steering_node:main',
        'manual_node = car_drive.manual_node:main',
    ]},
)
