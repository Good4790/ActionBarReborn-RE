// ABRDockFix —— 修复 ActionBar Reborn 1.1-2 "键盘弹出时按钮随机不出现"
//
// 逆向结论（见 docs/ActionBarReborn_1.1-2_逆向盘点.md）：
//   插件把自定义按钮挂进 UIKeyboardDockView 的唯一入口是
//   -setRightDockItem:（0x3442c）——它在这里自建一个 UIKeyboardDockItem 并打 tag。
//   也就是说：**只有系统调用 setRightDockItem: 的那一次，按钮才会被装上**。
//   UIKeyboard 会缓存 / 复用 dock view，某些弹出路径下不会再走这个方法，
//   于是这一轮键盘就没有按钮；收起再展开时触发了一次 setRightDockItem:，按钮才出现
//   —— 与你描述的现象完全一致。
//
// 修复思路：在 dock view 每次"上屏"时补一次回放（replay），直接调回
//   -setRightDockItem: 并把当前 right dock item 作为参数传进去。
//   插件自己的 hook 会忽略这个入参、重新造一个自己的 item 再交给 %orig，
//   所以对系统而言是"把右侧 item 换成它该有的那个"，不会叠加出多余的按钮。
//   两次回放（60ms / 300ms）覆盖"上屏早于布局"和"上屏晚于布局"两种时序。
//
// 附带日志：/var/tmp/abrdockfix.log（沙盒内失败则退到 tmp 目录），便于真机确认触发情况。

#import <UIKit/UIKit.h>
#import <QuartzCore/QuartzCore.h>
#import <objc/runtime.h>

#import <substrate.h>

// 私有类声明（UIKit 里没有公开头文件，Logos 需要知道它是 UIView 子类才能用 window/superview）
@interface UIKeyboardDockView : UIView
@end

#define ABR_LOG(...) ABRLog(__VA_ARGS__)

static NSString *const kABRReplaySeenKey = @"abr.replaySeen";

// ---- 日志（多候选路径：/var/tmp → 容器 tmp → /tmp） -------------------------
static void ABRLog(NSString *fmt, ...) {
    static NSString *path = nil;
    static BOOL inited = NO;
    if (!inited) {
        inited = YES;
        NSArray *cands = @[ @"/var/tmp/abrdockfix.log",
                            [NSTemporaryDirectory() stringByAppendingPathComponent:@"abrdockfix.log"],
                            @"/tmp/abrdockfix.log" ];
        for (NSString *p in cands) {
            if (p && [[NSFileManager defaultManager] isWritableFileAtPath:[p stringByDeletingLastPathComponent]]) {
                path = p;
                break;
            }
        }
    }
    va_list ap;
    va_start(ap, fmt);
    NSString *msg = [[NSString alloc] initWithFormat:fmt arguments:ap];
    va_end(ap);
    NSString *line = [NSString stringWithFormat:@"[%.3f] %@\n", CACurrentMediaTime(), msg];
    if (path) {
        FILE *f = fopen(path.UTF8String, "a");
        if (f) { fputs(line.UTF8String, f); fclose(f); return; }
    }
    NSLog(@"[ABRDockFix] %@", msg);
}

// ---- 回放：把"插件该做的 setRightDockItem:"再走一遍 --------------------------
static void ABRReplay(id dock, int shot) {
    if (!dock) return;

    // view 已经离开窗口就不用回放了（键盘收起后别硬塞）
    if ([dock respondsToSelector:@selector(window)] && ![dock window]) {
        ABR_LOG(@"shot%d skip: dock 已离开窗口", shot);
        return;
    }

    SEL setSel = NSSelectorFromString(@"setRightDockItem:");
    if (![dock respondsToSelector:setSel]) {
        ABR_LOG(@"shot%d skip: dock 不响应 setRightDockItem:", shot);
        return;
    }

    // 取当前右侧 item 作为入参（插件 hook 会忽略它、重建自己的 item）
    id item = nil;
    SEL getSel = NSSelectorFromString(@"rightDockItem");
    if ([dock respondsToSelector:getSel]) {
        @try {
            item = ((id (*)(id, SEL))objc_msgSend)(dock, getSel);
        } @catch (__unused NSException *e) { item = nil; }
    }
    if (!item) {
        SEL getSel2 = NSSelectorFromString(@"_rightDockItem");
        if ([dock respondsToSelector:getSel2]) {
            @try {
                item = ((id (*)(id, SEL))objc_msgSend)(dock, getSel2);
            } @catch (__unused NSException *e) { item = nil; }
        }
    }

    if (!item) {
        ABR_LOG(@"shot%d skip: 拿不到现有 right item（无可回放目标）", shot);
        return;
    }

    @try {
        ((void (*)(id, SEL, id))objc_msgSend)(dock, setSel, item);
        ABR_LOG(@"shot%d replay ok: dock=%p item=%p", shot, dock, item);
    } @catch (NSException *e) {
        ABR_LOG(@"shot%d replay 抛异常: %@", shot, e);
    }
}

static void ABRScheduleReplay(id dock) {
    // 两个时间点，覆盖"上屏早于布局"和"上屏晚于布局"
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.06 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{ ABRReplay(dock, 1); });
    dispatch_after(dispatch_time(DISPATCH_TIME_NOW, (int64_t)(0.30 * NSEC_PER_SEC)),
                   dispatch_get_main_queue(), ^{ ABRReplay(dock, 2); });
}

// ===========================================================================
%hook UIKeyboardDockView

// dock view 每次上屏都会走这里 —— 这是"键盘出现"最可靠的信号
- (void)didMoveToWindow {
    %orig;
    if (!self.window) return;                 // 收起键盘时不动作

    NSNumber *seen = objc_getAssociatedObject(self, (__bridge const void *)kABRReplaySeenKey);
    if (seen && seen.boolValue) {
        ABR_LOG(@"didMoveToWindow: 本实例本轮已回放过 dock=%p", self);
        return;
    }
    objc_setAssociatedObject(self, (__bridge const void *)kABRReplaySeenKey,
                             @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    ABR_LOG(@"didMoveToWindow: 上屏，安排回放 dock=%p", self);
    ABRScheduleReplay(self);
}

// 兜底：万一某些路径不产生 didMoveToWindow（view 复用到已有 window），
// 系统配置 dock item 时也补一次（每个实例每轮只补一次）
- (void)_configureDockItem:(id)item {
    %orig;
    NSNumber *seen = objc_getAssociatedObject(self, (__bridge const void *)kABRReplaySeenKey);
    if (seen && seen.boolValue) return;
    objc_setAssociatedObject(self, (__bridge const void *)kABRReplaySeenKey,
                             @YES, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    ABR_LOG(@"_configureDockItem: 兜底安排回放 dock=%p", self);
    ABRScheduleReplay(self);
}

// 收起键盘后清掉标记，下一次上屏可以再补
- (void)didMoveToSuperview {
    %orig;
    if (!self.superview) {
        objc_setAssociatedObject(self, (__bridge const void *)kABRReplaySeenKey,
                                 @NO, OBJC_ASSOCIATION_RETAIN_NONATOMIC);
    }
}

%end

// ---- 载入日志 -----------------------------------------------------------------
__attribute__((constructor)) static void ABRDockFixInit(void) {
    ABR_LOG(@"ABRDockFix 已注入 pid=%d", getpid());
}
