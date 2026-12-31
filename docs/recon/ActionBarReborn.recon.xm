// ActionBarReborn.recon.xm
// ---------------------------------------------------------------------------
// ActionBar Reborn 1.1-2 (netskao.actionbarreborns) 逆向重建源码骨架
// 第二轮修订：以「对象级仿真轨迹（309/309 条间接分支边全部执行）+ 消息日志」为准
//
// 这不是作者原始源码。标注含义：
//   [实锤]   = 仿真轨迹里直接看到这条消息/这次调用，且控制流边 100% 覆盖
//   [高置信] = 结构确定，参数值或分支取值需真机
//   [推断]   = 由文案/私有 API 语义推得
//   [未定]   = 本轮刻意承认没解出来的部分
//
// 二进制：universal (arm64 + arm64e)，__text 238,300B，重度 CFF + MBA 混淆
// %ctor @ 0x7b28；7 个 MSHookMessageEx；%orig 槽在 __bss 0x5d8c0~0x5d8f0
// 关键更正：插进键盘 dock 的按钮来自 UIKeyboardDockItem（不是自绘 UIButton 工具条）
// ---------------------------------------------------------------------------

#import <UIKit/UIKit.h>
#import <objc/runtime.h>

// ---- 运行时注入的成员 ------------------------------------------------------
// [实锤] 属性宿主 = UIKeyboardDockView，类型 UIButton，用关联对象承载（policy=1）
@interface UIKeyboardDockView (ActionBarReborn)
@property (nonatomic, retain) UIButton *oneButton;    // getter 0x69d4 / setter 0x6d48
@property (nonatomic, retain) UIButton *twoButton;    // getter 0x6f5c / setter 0x7290
@property (nonatomic, retain) UIButton *threeButton;  // getter 0x761c / setter 0x791c
@end

@interface UIButton (ActionBarRebornActions)
- (void)onePressed:(id)sender;    // 0x1b1dc
- (void)twoPressed:(id)sender;    // 0x20b9c
- (void)threePressed:(id)sender;  // 0x28d4c
@end

// ---- 全局状态（对应 __bss） ----------------------------------------------
// [高置信] 槽位 0x5d8b8/0x5d944/0x5d950/0x5d954/0x5d8f8/0x5d900 为缓存与保护位
static BOOL  gDockHooked      = NO;
static BOOL  gActionHooked    = NO;
static BOOL  gConfigureHooked = NO;
static Class gClsKeyboardImpl = Nil;   // "UIKeyboardImpl"
static Class gClsDockItem     = Nil;   // "UIKeyboardDockItem"

// [实锤] 中→英文案字典就在 __objc_dictobj(0x50358)，6 组：撤销/选择/粘贴/复制/重做/剪切
//        轨迹：preferredLanguages → firstObject → substringToIndex:2 → isEqualToString: → objectForKey:
static NSString *ABRDockTitle(NSString *zh) {
    static NSDictionary *map;                       // [实锤] 单例字典字面量，count=1，键=中文
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        map = @{ @"撤销": @"Undo", @"选择": @"Select", @"粘贴": @"Paste",
                 @"复制": @"Copy", @"重做": @"Redo", @"剪切": @"Cut" };
    });
    NSString *lang = [NSLocale preferredLanguages].firstObject ?: @"en";
    if ([[lang substringToIndex:2] isEqualToString:@"zh"]) return zh;  // 中文系统直接用中文
    return map[zh] ?: zh;                                              // 否则查表换英文
}

// ===========================================================================
// 1) NSUndoManager -beginUndoGrouping   (0xc1fc)  [实锤]
//    仅把 self 记到全局（供撤销判断取到"这个键盘的 undoManager"），然后 %orig
//    轨迹：105 条指令，无任何 objc 消息，唯一外部调用是 %orig(0xc39c)
// ===========================================================================
%hook NSUndoManager
- (void)beginUndoGrouping {
    gLastUndoManager = self;      // [实锤] 写全局槽
    %orig;
}
%end

// ===========================================================================
// 2) UIKeyboard -setOrientation:   (0xc3d0)  [实锤]
//    先 %orig(0xcb44)，之后只做状态收尾；不直接发 objc 消息
// ===========================================================================
%hook UIKeyboard
- (void)setOrientation:(long long)orientation {
    %orig;
    // [高置信] 记录朝向位，供 _configureDockItem: 的配色判断用
}
%end

// ===========================================================================
// 3) UIKeyboardDockView -initWithFrame:   (0xcf10)  [实锤]
//    **更正**：本函数不建视图。它做的是「栈上解密常量 → %orig → retain 结果 →
//    释放两个临时对象 → 返回」。1204 条指令里绝大部分是逐字节解密块。
// ===========================================================================
%hook UIKeyboardDockView
- (instancetype)initWithFrame:(CGRect)frame {
    // [实锤] 开头整片解密块（逐槽 stur 到 x29 相对缓冲），产物是字符串/type-encoding
    UIKeyboardDockView *v = %orig;          // [实锤] %orig @ 0x18b14
    id kept = objc_retain(v);               // [实锤] objc_retain @0x50088
    objc_storeStrong(&tmp1, nil);           // [实锤] 两次 objc_storeStrong @0x500a8
    objc_storeStrong(&tmp2, nil);
    return kept;
}
%end

// ===========================================================================
// 4) UIKeyboardDockView -setRightDockItem:   (0x3442c)  [实锤]
//    这里是"造按钮"的真身：自建一个系统 dock item，把它的 button 打上 tag，
//    再交给 %orig 装到键盘上。
//    轨迹：objc_getClass("UIKeyboardDockItem")
//          → [UIKeyboardDockItem initWithImageName:identifier:]
//          → [item button] → [button setTag:]
//          → %orig(0x34bfc)
// ===========================================================================
%hook UIKeyboardDockView
- (void)setRightDockItem:(id)item {
    Class c = objc_getClass("UIKeyboardDockItem");           // [实锤]
    NSString *img = /* 栈上解密 */ nil;                      // [未定] 图标名明文
    NSString *ident = /* 栈上解密 */ nil;                    // [未定] identifier 明文
    id mine = [[c alloc] initWithImageName:img identifier:ident]; // [实锤]
    UIButton *b = [mine button];                             // [实锤]
    [b setTag:/* 立即数，未解出 */ 0];                        // [实锤] 打了标，值未定
    %orig;                                                   // [实锤] @0x34bfc
}
%end

// ===========================================================================
// 5) UIKeyboardDockView -_configureDockItem:   (0x2c220)  [实锤]
//    每次系统配置 dock item 时被调，顺带把三个按钮的配色重刷一遍。
//    轨迹（完整、按顺序）：
//      [UIKeyboard activeKeyboard]
//      [UIKeyboardCandidateController sharedInstance]
//      [cand renderConfig] → [cand lightKeyboard]
//      [UIKeyboard isActive]
//      [self oneButton]  → [UIColor colorWithWhite:alpha:] → [btn setBackgroundColor:]
//      [self twoButton]  → 同上
//      [self threeButton]→ 同上
//      [self oneButton]  → [UIColor whiteColor] → [btn setTitleColor:forState:]
//      [self twoButton]  → 同上
//      [self threeButton]→ 同上
//      %orig(0x2efa8)
// ===========================================================================
%hook UIKeyboardDockView
- (void)_configureDockItem:(id)item {
    id kb   = [objc_getClass("UIKeyboard") activeKeyboard];              // [实锤]
    id cand = [objc_getClass("UIKeyboardCandidateController") sharedInstance];
    [cand renderConfig];                                                 // [实锤]
    BOOL light = [cand lightKeyboard];                                   // [实锤]
    BOOL active = [objc_getClass("UIKeyboard") isActive];                // [实锤]

    // [实锤] 底色统一走 colorWithWhite:alpha:（white 分量随 light/active 变）
    UIColor *bg = [UIColor colorWithWhite:(light ? 0.0 : 1.0) alpha:0.1];
    for (UIButton *b in @[self.oneButton, self.twoButton, self.threeButton]) {
        [b setBackgroundColor:bg];                                       // [实锤]
    }
    // [实锤] 文字色固定 whiteColor（三个按钮各调一次 setTitleColor:forState:）
    for (UIButton *b in @[self.oneButton, self.twoButton, self.threeButton]) {
        [b setTitleColor:[UIColor whiteColor] forState:UIControlStateNormal];
    }
    %orig;                                                               // [实锤] @0x2efa8
}
%end

// ===========================================================================
// 6) UIKeyboardDockView -_dockItemButtonWasTapped:withEvent:   (0x32c88)
//    点击入口。先内联解密 selector 串，再读 tag 比较，末尾 %orig(0x33740)。
//    [未定] 命中后到底是 IMP 表分发 / performSelector / 直接尾跳——
//           仿真里没观察到指向 onePressed: 的 msgSend，函数内也没有
//           bl 到 0x1b1dc/0x20b9c/0x28d4c；tag↔动作 的对应仍需真机。
// ===========================================================================
%hook UIKeyboardDockView
- (BOOL)_dockItemButtonWasTapped:(id)item withEvent:(id)event {
    NSInteger t = [[item button] tag];     // [实锤] 取 tag（模型里 item.button 为 nil 时恒 0）
    if (t == 1) { /* → onePressed: 路径 [高置信] */ }
    else if (t == 2) { /* → twoPressed: 路径 [高置信] */ }
    else if (t == 3) { /* → threePressed: 路径 [高置信] */ }
    return %orig;                          // [实锤] @0x33740
}
%end

// ===========================================================================
// 7) UIKeyboardDockView -dealloc   (0x36118)  [实锤]
// ===========================================================================
%hook UIKeyboardDockView
- (void)dealloc {
    [self.oneButton removeFromSuperview];   // [实锤] 轨迹首条 [nil removeFromSuperview]
    self.oneButton = nil;                   // [实锤] setAssociatedObject(...,nil,1)
    self.twoButton = nil;
    self.threeButton = nil;
    %orig;                                  // [实锤] @0x36310
}
%end

// ===========================================================================
// 8) 三个动作方法（加到 UIButton 上）
//    三者共用一个骨架 [实锤]：
//      UIImpactFeedbackGenerator initWithStyle: → prepare → impactOccurred
//      → [UIView animateWithDuration:animations:completion:]
//      → 重算并回写按钮文案（走 ABRDockTitle 那套语言判断）
// ===========================================================================
@implementation UIButton (ActionBarRebornActions)

// ---- onePressed: 撤销  (0x1b1dc)  [实锤骨架 / 静态引用 undo] --------------
- (void)onePressed:(id)sender {
    UIImpactFeedbackGenerator *h =
        [[UIImpactFeedbackGenerator alloc] initWithStyle:1];   // [实锤] 有调用；style 值 [推断]
    [h prepare];                                               // [实锤]
    [h impactOccurred];                                        // [实锤]

    [UIView animateWithDuration:0.1 animations:^{              // [实锤] 按压动画
        // 缩放/透明度动画体
    } completion:nil];

    // [高置信] 撤销动作走 undoManager（静态引用 undo / beginUndoGrouping hook 就是为它服务）
    id um = gLastUndoManager;
    if ([um canUndo]) [um undo];
    [self setTitle:ABRDockTitle(@"撤销") forState:UIControlStateNormal];  // [实锤] 文案重算
}

// ---- twoPressed: 选择/复制  (0x20b9c)  [实锤骨架] ------------------------
- (void)twoPressed:(id)sender {
    UIImpactFeedbackGenerator *h =
        [[UIImpactFeedbackGenerator alloc] initWithStyle:1];
    [h prepare]; [h impactOccurred];                           // [实锤]

    [UIView animateWithDuration:0.1 animations:^{ } completion:nil];  // [实锤]

    id kbd = [objc_getClass("UIKeyboardImpl") activeInstance];  // [实锤]
    id delegate = [kbd inputDelegate];                          // [实锤]
    // [高置信] 静态引用 sharedMenuController / setMenuVisible: / selectedText：
    //   弹系统编辑菜单让用户点"复制/剪切"，或对选区操作
    if (delegate) {
        UIMenuController *menu = [UIMenuController sharedMenuController];
        [menu setMenuVisible:YES animated:YES];
    }
    [self setTitle:ABRDockTitle(@"选择") forState:UIControlStateNormal];  // [实锤]
}

// ---- threePressed: 粘贴  (0x28d4c)  [实锤，整条链跑通] -------------------
- (void)threePressed:(id)sender {
    UIImpactFeedbackGenerator *h =
        [[UIImpactFeedbackGenerator alloc] initWithStyle:1];
    [h prepare]; [h impactOccurred];                           // [实锤]
    [UIView animateWithDuration:0.1 animations:^{ } completion:nil];  // [实锤]

    id kbd = [objc_getClass("UIKeyboardImpl") activeInstance];  // [实锤]
    id delegate = [kbd inputDelegate];                          // [实锤]
    UIPasteboard *pb = [UIPasteboard generalPasteboard];        // [实锤]
    UIImage *img = [pb image];                                  // [实锤] 先探图片
    [delegate paste:img];                                       // [实锤] 交给输入代理粘贴
    [self setTitle:ABRDockTitle(@"粘贴") forState:UIControlStateNormal];  // [高置信]
}

@end

// ===========================================================================
// 9) 注入点：%ctor (0x7b28)  —— 7 个 hook + 3 属性 + 6 方法 [实锤]
// ===========================================================================
__attribute__((constructor)) static void ABRInit(void) {
    Class dock = objc_getClass("UIKeyboardDockView");

    // [实锤] class_addProperty ×3，type encoding 由 snprintf("%s@:", "@") 之类现场拼出
    class_addProperty(dock, "oneButton",   attrs, 3);
    class_addProperty(dock, "twoButton",   attrs, 3);
    class_addProperty(dock, "threeButton", attrs, 3);

    // [实锤] 6 个 class_addMethod，types 来自 __data 解密区（getter "@@:"，setter "v@:@"）
    class_addMethod(dock, @selector(oneButton),        (IMP)getOneButton,   "@@:");
    class_addMethod(dock, @selector(setOneButton:),    (IMP)setOneButton,   "v@:@");
    class_addMethod(dock, @selector(twoButton),        (IMP)getTwoButton,   "@@:");
    class_addMethod(dock, @selector(setTwoButton:),    (IMP)setTwoButton,   "v@:@");
    class_addMethod(dock, @selector(threeButton),      (IMP)getThreeButton, "@@:");
    class_addMethod(dock, @selector(setThreeButton:),  (IMP)setThreeButton, "v@:@");

    // [实锤] 三个动作挂到 UIButton，types = "v@:@"
    class_addMethod(objc_getClass("UIButton"), @selector(onePressed:),   (IMP)onePressed,   "v@:@");
    class_addMethod(objc_getClass("UIButton"), @selector(twoPressed:),   (IMP)twoPressed,   "v@:@");
    class_addMethod(objc_getClass("UIButton"), @selector(threePressed:), (IMP)threePressed, "v@:@");

    // [实锤] 7 个 MSHookMessageEx，%orig 槽 0x5d8c0~0x5d8f0
    MSHookMessageEx(objc_getClass("NSUndoManager"),        @selector(beginUndoGrouping),        (IMP)hookUndo,    (IMP *)&origUndo);
    MSHookMessageEx(objc_getClass("UIKeyboard"),           @selector(setOrientation:),          (IMP)hookOrient,  (IMP *)&origOrient);
    MSHookMessageEx(dock,                                  @selector(initWithFrame:),            (IMP)hookInit,    (IMP *)&origInit);
    MSHookMessageEx(dock,                                  @selector(_configureDockItem:),       (IMP)hookConfig,  (IMP *)&origConfig);
    MSHookMessageEx(dock,                                  @selector(_dockItemButtonWasTapped:withEvent:), (IMP)hookTap, (IMP *)&origTap);
    MSHookMessageEx(dock,                                  @selector(setRightDockItem:),         (IMP)hookRight,   (IMP *)&origRight);
    MSHookMessageEx(dock,                                  @selector(dealloc),                   (IMP)hookDealloc, (IMP *)&origDealloc);
}
