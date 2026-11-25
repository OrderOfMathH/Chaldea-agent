"""AP recovery row brightness candidates; no item identity or resource input.

Adapted from Mash cv.py::_ap_recovery_row_enabled (MIT, copyright 2026
ZaiZheTingDun). See third_party/Mash-LICENSE.txt and
docs/SOURCE_REUSE_AUDIT_2026-11-10.md. Unlike the original, invalid input or
off-image sampling raises instead of clipping or reporting a disabled row.
"""
import cv2
import numpy as np


def read_ap_recovery_row(image, matched_icon_box):
    """Read a BGR frame and an already located icon's pixel [x,y,w,h] box.

    Brightness alone does not establish the AP page, item type, inventory,
    confirmation state or successful AP recovery. Those remain caller work.
    """
    if (not isinstance(image,np.ndarray) or image.dtype!=np.uint8 or
            image.ndim!=3 or image.shape[2]!=3 or image.size==0):
        raise ValueError('ap_row_bgr_uint8_image_required')
    if (not isinstance(matched_icon_box,(list,tuple)) or len(matched_icon_box)!=4 or
            any(isinstance(v,bool) or not isinstance(v,(int,float,np.integer,np.floating)) or
                not np.isfinite(v) for v in matched_icon_box)):
        raise ValueError('ap_row_icon_rectangle_invalid')
    height,width=image.shape[:2]
    x,y,w,h=matched_icon_box
    if x<0 or y<0 or w<=0 or h<=0 or x+w>width or y+h>height:
        raise ValueError('ap_row_icon_rectangle_invalid')
    center_y=y+h/2
    x1,x2=round(.35*width),round(.75*width)
    y1,y2=round(center_y-.055*height),round(center_y+.055*height)
    if not (0<=x1<x2<=width and 0<=y1<y2<=height):
        raise ValueError('ap_row_sampling_rectangle_invalid')
    gray=cv2.cvtColor(image[y1:y2,x1:x2],cv2.COLOR_BGR2GRAY)
    dark_fraction=float(np.mean(gray<95))
    return dict(status='candidate',enabled=dark_fraction<.55,
        dark_fraction=dark_fraction,mean_luma=float(np.mean(gray)),
        box=[x1,y1,x2-x1,y2-y1],execution_ready=False,device_dispatch=False)
