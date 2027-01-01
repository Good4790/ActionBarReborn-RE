TARGET := iphone:clang:16.5:15.0
ARCHS = arm64 arm64e

INSTALL_TARGET_PROCESSES = SpringBoard

include $(THEOS)/makefiles/common.mk

TWEAK_NAME = ABRDockFix
ABRDockFix_FILES = Tweak.xm
ABRDockFix_CFLAGS = -fobjc-arc -O2 -Wno-unused-function
# roothide 没有稳定的 /var/jb：按落点补相对 rpath，找不到 CydiaSubstrate 软链时也能定位 ElleKit
ABRDockFix_LDFLAGS = -Wl,-rpath,@loader_path/../../../Library/Frameworks -Wl,-rpath,@loader_path/../../../usr/lib

include $(THEOS_MAKE_PATH)/tweak.mk
