TARGET := iphone:clang:latest:15.0
ARCHS = arm64 arm64e

INSTALL_TARGET_PROCESSES = SpringBoard

include $(THEOS)/makefiles/common.mk

TWEAK_NAME = ABRDockFix
ABRDockFix_FILES = Tweak.xm
ABRDockFix_CFLAGS = -fobjc-arc -O2

include $(THEOS_MAKE_PATH)/tweak.mk
