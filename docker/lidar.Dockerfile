# Reuse the project's patched Foxglove bridge, including its publisher allowlist fix.
FROM waterway/ros2-manual-dashboard:jazzy
RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-jazzy-urg-node && rm -rf /var/lib/apt/lists/*
COPY src/car_lidar /opt/car_lidar_ws/src/car_lidar
WORKDIR /opt/car_lidar_ws
RUN /bin/bash -c 'source /opt/ros/jazzy/setup.bash && colcon build --packages-select car_lidar'
CMD ["bash", "-c", "source /opt/ros/jazzy/setup.bash && source /opt/car_lidar_ws/install/setup.bash && exec ros2 launch car_lidar ust10lx.launch.py"]
