#!/bin/bash
cd "$(dirname "$0")"
echo 'FrameShelf 个人版 · 可选声音理解组件'
echo '需要联网下载约 6.6 GB 模型及运行组件，只下载公开模型，照片和视频不会上传。'
echo '完成后关掉此窗口，重新打开软件即可。中断后可再次打开继续。'
/bin/bash ./install.sh
frame_result=$?
if [[ "$frame_result" != 0 ]]; then echo '安装尚未完成，请保留窗口中的错误信息。'; fi
read -r -p '按回车关闭窗口。'
exit "$frame_result"
