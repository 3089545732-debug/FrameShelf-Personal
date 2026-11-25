"""The maintained wheel uses a different distribution name from its module."""
from PyInstaller.utils.hooks import copy_metadata
datas=copy_metadata('webrtcvad-wheels')
