# Godot 编码最佳实践

GDScript 与 C#。先读本文件里对应语言的小节；落到具体问题时再读条目。

## GDScript

新写的 `.gd` 一律按 [guide.md](guide.md) 写（Tab 缩进、无空行、无 `#` 注释、除词运算符与续行行首运算符外不写空格）。那份是唯一口径，并**显式覆盖** [entries/style-guide.md](entries/style-guide.md) 的第 217（空行）、238（行宽）、391（空白）条；上游那份其余部分照常执行。

场景属性桥接（setter-only：先赋值、`await ready` 再写子节点；优先 `%`；getter 可省略；尽量不在 `_ready` 刷 UI）
[entries/scene-property-setter-bridge.md](entries/scene-property-setter-bridge.md)

本节点 `ready` 发出时，同场景已声明子节点的 `_ready()` 已经跑完；setter 写法仍以场景属性桥接为准。
[entries/export-setter-await-ready.md](entries/export-setter-await-ready.md)

访问**本 tscn** 的 unique 子节点直接用 `%`。尽可能不用 `@onready`，除非量到性能问题再缓存。不能跨进子 tscn 或外部 tscn。
[entries/onready-cache-percent.md](entries/onready-cache-percent.md)
[entries/unique-name-only-within-same-tscn.md](entries/unique-name-only-within-same-tscn.md)

子节点要访问所属场景根时用 `owner`，不要用 `get_parent()` 硬链。禁止 `get_node` 字符串路径：本场景用 `%`，跨场景用对方根上的公开 API
[entries/owner-vs-get-parent.md](entries/owner-vs-get-parent.md)
[entries/no-get-node.md](entries/no-get-node.md)

要被外场景调用的场景根写 `class_name`，调用方直接调方法，不要 `call("方法名")`
[entries/no-string-call.md](entries/no-string-call.md)

对场景中应存在的 unique 节点不要写多余 null 检查，让错误尽早暴露
[entries/unique-nodes-no-null-guard.md](entries/unique-nodes-no-null-guard.md)

属性 setter 内对同名赋值由引擎写入隐式后备存储；无自定义 getter 时不必再声明 `_x` 后备字段，只写 setter 即可
[entries/property-setter-self-assign.md](entries/property-setter-self-assign.md)

`Resource` / `RefCounted` 数据类同样用 setter 自赋值 + 隐式后备，不必显式 `_backing`；仅构造期需绕过 setter 时例外
[entries/refcounted-backing-properties.md](entries/refcounted-backing-properties.md)

只等信号一次时直接 `await`，不要为这一次另写 `_on_*`
[entries/await-signal-once.md](entries/await-signal-once.md)

读的是稳定状态用属性；无参、只交出已有节点或算好的值时也用属性，不要写成无参方法。每次调用都新建对象时用 `new_` / `create_`，不要用 `get_`
[entries/property-vs-method-naming.md](entries/property-vs-method-naming.md)

懒加载资源用与语义同名的 `var` + getter，每一项只判断自己的成员
[entries/lazy-resource-same-name-getter.md](entries/lazy-resource-same-name-getter.md)

编写或审查 GDScript 时对照清单
[entries/review-checklist.md](entries/review-checklist.md)

## C#

在 C# 中把引擎 API 当成高成本边界，优先缓存、合并写回并减少重复跨边界调用。
[entries/csharp-api-cost.md](entries/csharp-api-cost.md)

对外 API 优先写重载而不是默认参数，让每种调用形态都有明确签名；仅热频代码为降低调用栈才用默认参数，且要有性能依据。
[entries/csharp-overload-over-default-param.md](entries/csharp-overload-over-default-param.md)

占位符用 `GetNode<InstancePlaceholder>`，不要另写死 `res://` 路径，也不要 `Duplicate()`。进树前要注入依赖时走 `GetInstancePath()`，否则 `CreateInstance()`。本 tscn 内部节点用 unique name + `field ??=`，不对仅由场景结构决定的引用做 `[Export]`；unique name 不能跨 tscn。
[entries/csharp-scene-access.md](entries/csharp-scene-access.md)
