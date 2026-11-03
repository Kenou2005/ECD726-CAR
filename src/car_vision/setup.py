from glob import glob

from setuptools import find_packages, setup

package_name = 'car_vision'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
        ('share/' + package_name, ['README.md']),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='root',
    maintainer_email='root@todo.todo',
    description='RealSense camera subscriptions and compressed dashboard previews',
    license='TODO: License declaration',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'camera_test = car_vision.camera_test:main',
            'dashboard_preview = car_vision.dashboard_preview:main',
            'h264_preview = car_vision.h264_preview:main',
        ],
    },
)
