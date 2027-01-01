TARGET := iphone:clang:16.5:15.0
ARCHS = arm64

INSTALL_TARGET_PROCESSES = SpringBoard

include $(THEOS)/makefiles/common.mk

TWEAK_NAME = ABRDockFix
ABRDockFix_FILES = Tweak.xm
ABRDockFix_CFLAGS = -fobjc-arc -O2 -Wno-unused-function
# 只编 arm64：theos 自带 clang11 只能出 arm64e ABI v0（cpusubtype 0x2），iOS16 上会 SIGBUS；
# arm64 slice 在 arm64e 进程里同样可用（dyld 会挑兼容 slice），这是最稳的落地方式。
# roothide 没有稳定的 /var/jb：按落点补相对 rpath
ABRDockFix_LDFLAGS = -Wl,-rpath,@loader_path/../../../Library/Frameworks -Wl,-rpath,@loader_path/../../../usr/lib

include $(THEOS_MAKE_PATH)/tweak.mk
