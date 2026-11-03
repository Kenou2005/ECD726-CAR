# Qt build/runtime dependencies for a local build of the pinned upstream tool.
# The application is compiled in the mounted workspace, not distributed here.
FROM ros:jazzy-ros-base
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential ca-certificates git procps psmisc \
    qtbase5-dev qtbase5-private-dev qtdeclarative5-dev \
    qtquickcontrols2-5-dev libqt5serialport5-dev qtconnectivity5-dev \
    qtpositioning5-dev libqt5gamepad5-dev libqt5svg5-dev \
    qml-module-qtquick2 qml-module-qtquick-window2 qml-module-qtquick-layouts \
    qml-module-qtquick-controls qml-module-qtquick-controls2 \
    qml-module-qtquick-dialogs qml-module-qtquick-extras \
    qml-module-qt-labs-folderlistmodel qml-module-qt-labs-settings \
    qml-module-qt-labs-platform qml-module-qtgraphicaleffects \
    libgl1-mesa-dri libxkbcommon-x11-0 \
    && rm -rf /var/lib/apt/lists/*
ENV QT_QPA_PLATFORM=offscreen \
    QT_QUICK_BACKEND=software \
    LIBGL_ALWAYS_SOFTWARE=1
WORKDIR /work
CMD ["sleep", "infinity"]
