"""Fetch pinned official bridge source and enforce its client topic allowlist.

The ROS 3.6.0 SDK bridge parses client_topic_whitelist but does not use it when
creating client publishers. Check at the shared publisher factory so every
client transport is covered. Exact replacements fail if upstream changes.
"""
import hashlib
import io
from pathlib import Path
import tarfile
import urllib.request

commit = '115b582496834d07e6ac6e8acf5676a883c6aec6'  # official ros-v3.6.0
archive = urllib.request.urlopen(
    f'https://codeload.github.com/foxglove/foxglove-sdk/tar.gz/{commit}', timeout=120).read()
expected = 'c35319f6adc02a8de833f24932eeae7bfe5c15dfb7466abd36ab066663ecb779'
assert hashlib.sha256(archive).hexdigest() == expected, 'Bridge archive checksum mismatch'
root = Path('/opt/waterway-bridge-source')
with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
    for member in tar:
        if '/ros/src/foxglove_bridge/' in member.name:
            tar.extract(member, root, filter='data')
package = root / f'foxglove-sdk-{commit}/ros/src/foxglove_bridge'

def replace(path, old, new):
    text = path.read_text()
    assert text.count(old) == 1, f'Patch no longer matches: {path}'
    path.write_text(text.replace(old, new))

replace(package / 'include/foxglove_bridge/ros2_foxglove_bridge.hpp',
        '  std::vector<std::regex> _topicWhitelistPatterns;',
        '  std::vector<std::regex> _clientTopicWhitelistPatterns;\n'
        '  std::vector<std::regex> _topicWhitelistPatterns;')
source = package / 'src/ros2_foxglove_bridge.cpp'
replace(source,
        '  const auto clientTopicWhiteListPatterns = parseRegexStrings(this, clientTopicWhiteList);',
        '  _clientTopicWhitelistPatterns = parseRegexStrings(this, clientTopicWhiteList);')
replace(source, '  // Create a JSON parser for this schema if needed',
        '  if (!matchesRegex(topicName, _clientTopicWhitelistPatterns)) {\n'
        '    throw std::runtime_error("Client topic is not allowed: " + topicName);\n'
        '  }\n\n  // Create a JSON parser for this schema if needed')
print(package)
