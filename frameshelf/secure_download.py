"""Verified HTTPS for portable model downloads on macOS and Windows."""
import ssl
import threading
import urllib.error
from pathlib import Path

import truststore

_per_thread=threading.local()


def verified_context():
    """Use the operating system's trust and the application's public CA bundle."""
    context=getattr(_per_thread,'context',None)
    if context is None:
        bundle=Path(__file__).with_name('cacert.pem')
        if not bundle.is_file():raise RuntimeError('软件的安全证书文件缺失，请重新安装 FrameShelf。')
        context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        context.load_verify_locations(cafile=str(bundle))
        if context.verify_mode!=ssl.CERT_REQUIRED or not context.check_hostname:
            raise RuntimeError('安全证书验证未启用，已停止下载。')
        _per_thread.context=context
    return context


def describe_error(error):
    reason=error.reason if isinstance(error,urllib.error.URLError) else error
    if isinstance(reason,ssl.SSLCertVerificationError) or 'CERTIFICATE_VERIFY_FAILED' in str(reason):
        return '无法验证下载服务器的安全证书。请检查电脑日期、网络代理或安全软件设置，然后重试。'
    return str(error)
