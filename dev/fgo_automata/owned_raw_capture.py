"""Strict raw representation codec only; no device, subprocess or controller."""
import hashlib
import io
import struct
import zlib

GZIP_FOOTER=b'\n__AUTOMATA_CAPTURE_RC 0\n'


def gzip_script(display):
    if type(display) is not int or not 0<=display<2**64:raise ValueError('capture_display_invalid')
    # Fixed readonly pipeline. The screencap exit status is INSIDE the gzip
    # payload, so neither pipe success nor ADB exec-out's status masks failure.
    return ('{ screencap -d '+str(display)+'; r=$?; printf "\\n__AUTOMATA_CAPTURE_RC %s\\n" "$r"; } | gzip -1')


def decompress(data):
    if len(data)>68*1024*1024:raise ValueError('capture_gzip_size_exceeded')
    codec=zlib.decompressobj(16+zlib.MAX_WBITS)
    try:raw=codec.decompress(data,4096*4096*4+16+len(GZIP_FOOTER)+1)
    except zlib.error as exc:raise ValueError('capture_gzip_corrupt') from exc
    if not codec.eof or codec.unused_data or codec.unconsumed_tail:raise ValueError('capture_gzip_incomplete_or_trailing')
    if not raw.endswith(GZIP_FOOTER):raise ValueError('capture_remote_exit_not_zero')
    return raw[:-len(GZIP_FOOTER)]


def prepare():
    # Load codec dependencies before any frame is requested. No dummy frame,
    # timestamp rewriting, device call or accepted evidence is generated.
    import numpy
    from PIL import Image
    from mumu_capture import decode_adb_raw


def decode(raw):
    from mumu_capture import decode_adb_raw
    from PIL import Image
    if len(raw)<16:raise ValueError('raw_header_16_required')
    w,h,fmt,space=struct.unpack('<IIII',raw[:16])
    if not 0<w<=4096 or not 0<h<=4096 or fmt not in (1,2):
        raise ValueError('raw_geometry_or_format_unsupported')
    if space!=1:raise ValueError('raw_non_srgb_unsupported')
    if len(raw)!=16+w*h*4:raise ValueError('raw_packed_stride_length_required')
    rgb=decode_adb_raw(raw)
    output=io.BytesIO()
    Image.fromarray(rgb,'RGB').save(output,format='PNG',compress_level=1)
    return output.getvalue(),[w,h],dict(header_bytes=16,pixel_format=fmt,
        colorspace=space,colorspace_name='sRGB',row_bytes=w*4,
        raw_sha256=hashlib.sha256(raw).hexdigest(),raw_bytes=len(raw),
        decoded_RGB_sha256=hashlib.sha256(rgb.tobytes()).hexdigest(),
        pixel_hash_domain='original_resolution_row_major_RGB_bytes',
        png_hash_domain='lossless_RGB_png_derived_from_adb_raw_sha256',
        raw_hash_domain='original_adb_screencap_raw_bytes_sha256',
        conversion='RGBA_or_RGBX_to_RGB_no_resize_no_color_transform',
        original_adb_png=False)
