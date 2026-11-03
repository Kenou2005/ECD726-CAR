FROM ros:jazzy-ros-base
RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-jazzy-serial-driver ros-jazzy-foxglove-bridge \
    python3-colcon-common-extensions python3-pytest python3-websockets \
    && rm -rf /var/lib/apt/lists/*
COPY prepare-restricted-bridge.py /opt/waterway/prepare-restricted-bridge.py
RUN python3 /opt/waterway/prepare-restricted-bridge.py > /tmp/bridge-package
RUN /bin/bash -c 'source /opt/ros/jazzy/setup.bash && \
    cmake -S "$(cat /tmp/bridge-package)" -B /tmp/bridge-build \
      -DCMAKE_INSTALL_PREFIX=/opt/ros/jazzy -DCMAKE_BUILD_TYPE=Release \
      -DBUILD_TESTING=OFF -DFOXGLOVE_BRIDGE_REMOTE_ACCESS=OFF && \
    cmake --build /tmp/bridge-build --parallel 2 && \
    cmake --install /tmp/bridge-build && rm -rf /tmp/bridge-build /tmp/bridge-package'
LABEL waterway.foxglove-client-allowlist-patch="ros-v3.6.0-factory-check-v1"
WORKDIR /ros2_ws
CMD ["sleep", "infinity"]
