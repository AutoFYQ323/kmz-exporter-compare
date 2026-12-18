# -*- coding: utf-8 -*-
"""Help text. Each string is a translation key. The window uses the settings list."""

from qgis.PyQt.QtCore import QSize, Qt
from qgis.PyQt.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .i18n import localize_button_box, tr
from .qtutil import apply_taskbar_window, run_dialog

_ROW_H = 40
PAGES = (
    ("快速开始", "<p><b>从哪里开始</b></p><p>主页顶栏从左到右是语言、导入、导出、帮助、设置。帮助只在这里，各功能页没有帮助按钮。下面第一行是导出 KMZ、手动样式、自动样式、坐标对比；第二行是图层对比、KMZ 字段匹配、KMZ 修改。</p><p><b>注意</b></p><p>窗口单独出现在任务栏，可以单独最小化。第一次打开跟随 QGIS 的界面语言，九种语言里没有对应时用英文。手动换过语言后会记住。图层面板里的清空、编辑、复制请用 Layers Panel Tools。</p>"),
    ("导出 KMZ", "<p><b>做什么</b></p><p>按当前工程的图层组写出 KMZ 或 KML。点图标和分类颜色与地图一致。显示字段默认是基于标注，用 QGIS 里的标注，可以是字段、表达式或规则。图层没有标注时，这一项是红字。</p><p><b>怎么用</b></p><p>列是导出、图层、预览、导出名称、显示字段、分类、字段、备注。备注列出将要导出的字段，和图层分享原来图层列的宽度，图层占 65%，备注占 35%，两列都可以拖。设置里关掉「显示备注列」后，备注收起，宽度还给图层，字段仍按「字段」里的选择导出。上面是范围、仅勾选图层、显示摘要、导出空图层、空名称，旁边是短的 FID 和设置。下一行是共用字段。底部左边是方案，右边是刷新、全选/全不选、返回主页面、导出 KMZ。按 Esc 也回主页。方案要点加载方案才套用。设置里还可以关掉「基于标注未配置时先询问」。</p>"),
    ("手动样式", "<p><b>做什么</b></p><p>被替换 KMZ 和参考 KMZ 的文件夹名对不上时用。先配对，再把参考文件的图标和气泡套到被替换数据上。默认按参考的文件夹结构和名称输出，几何和属性仍来自被替换文件。</p><p><b>怎么用</b></p><p>把两个 KMZ 拖进虚线框，或点「选择被替换图层」「选择参考图层」。点「执行替换」后弹出匹配页。方案列表只是名单，点加载方案才套用勾选和配对。配成空的不套用。输出可以是 KMZ 或 KML，不能和被替换文件、参考文件是同一个。点「返回主页面」或按 Esc 回到主页。有未匹配图层时，设置里可以关掉执行前的询问。</p>"),
    ("自动样式", "<p><b>做什么</b></p><p>文件夹名一致时，用参考 KMZ 的图标和气泡替换被替换 KMZ 的样式。几何和属性仍来自被替换文件。</p><p><b>怎么用</b></p><p>拖入或选择被替换图层、参考图层。点「执行替换并导出（输出图层）」，选择一个新的 KMZ 或 KML。结果窗口里绿色表示已替换，红色表示没套上。点「返回主页面」或按 Esc 回到主页。输出文件已存在时，设置里可以关掉覆盖前的询问。</p>"),
    ("坐标对比", "<p><b>做什么</b></p><p>把左侧图层和当前工程图层按容差比较。可以只要重叠部分，或只要不重叠部分。结果写成新的内存图层，放在「KMZ对比」组，几何已转到工程坐标系。</p><p><b>怎么用</b></p><p>左上角可以切到「导入 KML / KMZ」，也可以切到「在 QGIS 选择」。右边是对比类型、容差、保存编辑模式、方案和运行。方案要点加载方案才套用。距离按米计算后再和容差比。容差最小到厘米，1.00 是 1 米，0.01 是 1 厘米，默认 0.20 米，也可以设成 0。点、线、面、刷新图层在下面第一行；自动匹配、已匹配、未匹配、清空配对、空图层在第二行。左边拖到右边同一类型的行上完成配对。空图层可以隐藏要素数为 0 的图层，默认显示。清空配对前会询问，这项在设置里可以关掉。按 Esc 回到主页。</p>"),
    ("图层对比", "<p><b>做什么</b></p><p>按图层组路径比较要素数量与 Name，或只按点、线、面统计数量，或比较图层名称与字段。同名图层靠所在文件夹区分。只比较 KMZ 里写出来的字段。要素写了但没有字段时，记一行「KMZ 没有写出字段」。</p><p><b>怎么用</b></p><p>把 KMZ 拖进虚线框，或点「选择 KMZ 文件」。对比方式顺序为：要素数量与 Name、按几何类型、图层名称与字段。点「开始对比」。图层名称与字段的结果以列表显示，可复制或导出报告。点「返回主页面」或按 Esc 回到主页。上次的 KMZ 路径可以在设置里关掉记忆。</p>"),
    ("KMZ 字段匹配", "<p><b>做什么</b></p><p>按参考 KMZ 或 KML 的字段和气球导出。QGIS 图层与同几何类型的 KMZ 图层配对，字段可以改导出名。拆开分类后，每一类是单独一行。</p><p><b>怎么用</b></p><p>上面一行是模糊匹配、参考气球、显示摘要、导出空图层，右边是短的 FID 和设置。下一行是更换参考、图层自动匹配、导出 KMZ、导出 QGIS。左右两块的分界可以拖，列宽拖过之后会记住。树的底部列出还没被用到的 KMZ 图层，只显示图层名。「隐藏已匹配图层」默认开着：一个 KMZ 被选过一次，其他行的下拉框里不再出现。关掉后，已匹配的 KMZ 仍出现在其他下拉框里，但不能再选。「允许同一 KMZ 被多次匹配」默认关，要先关掉隐藏才能打开；打开后，同一个 KMZ 可以同时配给多个 QGIS 图层。导出字段名写了、来源空着时，仍写出这一列，值是空的。</p>"),
    ("KMZ 修改", "<p><b>做什么</b></p><p>打开一个 KMZ 或 KML，改文件夹名、图层名、顺序、摘要和显示字段。每个图层只占一行。图标、气球和要素条数不变。</p><p><b>怎么用</b></p><p>顶部四个按钮同一行：选择 KMZ/KML、上移、下移、保存修改，右边是总摘要开关。列是摘要、类型、图层、显示字段、字段值。拖到两行之间会空出一条缝。保存只改动和打开时不一样的名称、摘要或显示字段。覆盖源文件前会询问，改了显示字段再确认一次，这两项都在设置里。</p>"),
    ("偏好设置", "<p><b>做什么</b></p><p>主页的设置打开一个窗口，左边是功能名单，右边是这一页的选项。这些选项只留在本机，不写进方案。</p><p><b>里面有什么</b></p><p>导出 KMZ 可以开关备注列，也可以在数量对不上、分类没勾全、基于标注还没配置时先询问。字段匹配里，「隐藏已匹配图层」默认开着，管的是下拉框；「允许同一 KMZ 被多次匹配」默认关，要先关掉隐藏才能打开。导出 GPKG 时附带工程，并把内部主键从业务字段里拿开。其余页面各有自己的确认项。窗口大小和全部配置的恢复在「通用」页。</p>"),
)

_STYLE = """
#KmzHelp {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #d7f4fb, stop:0.42 #7ec8e3, stop:1 #0b6e99);
}
#KmzHelp QListWidget#helpNav {
    background: #f4fbfe;
    color: #023e8a;
    border: 1px solid #01579b;
    border-radius: 12px;
    outline: none;
    font-size: 13px;
    padding: 4px;
}
#KmzHelp QListWidget#helpNav::item {
    padding: 4px 10px;
    border-radius: 8px;
}
#KmzHelp QListWidget#helpNav::item:selected {
    background: #cfe3f7;
    color: #17324d;
}
#KmzHelp QWidget#helpPage {
    background: #f4fbfe;
    border: 1px solid #01579b;
    border-radius: 12px;
}
#KmzHelp QTextBrowser {
    background: #ffffff;
    color: #17324d;
    border: none;
    font-size: 13px;
}
"""


def show_help(parent=None):
    dialog = QDialog(None)
    apply_taskbar_window(dialog)
    dialog.setObjectName("KmzHelp")
    dialog.setStyleSheet(_STYLE)
    dialog.setWindowTitle(tr("帮助"))
    root = QVBoxLayout(dialog)
    root.setContentsMargins(12, 12, 12, 12)
    root.setSpacing(10)
    body = QHBoxLayout()
    body.setSpacing(10)
    nav = QListWidget()
    nav.setObjectName("helpNav")
    nav.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    nav.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    nav.setUniformItemSizes(True)
    nav.setSpacing(0)
    stack = QStackedWidget()
    for title, html in PAGES:
        page = QWidget()
        page.setObjectName("helpPage")
        page.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        lay = QVBoxLayout(page)
        lay.setContentsMargins(14, 12, 14, 12)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        browser.setHtml(tr(html))
        lay.addWidget(browser, 1)
        item = QListWidgetItem(tr(title))
        item.setSizeHint(QSize(168, _ROW_H))
        nav.addItem(item)
        stack.addWidget(page)
    nav.setFixedWidth(188)
    nav.setFixedHeight(_ROW_H * nav.count() + 18)
    nav.currentRowChanged.connect(stack.setCurrentIndex)
    nav.setCurrentRow(0)
    body.addWidget(nav, 0)
    body.addWidget(stack, 1)
    root.addLayout(body, 1)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
    localize_button_box(buttons)
    buttons.rejected.connect(dialog.reject)
    buttons.clicked.connect(dialog.accept)
    root.addWidget(buttons)
    dialog.setMinimumSize(760, _ROW_H * len(PAGES) + 96)
    dialog.resize(860, _ROW_H * len(PAGES) + 120)
    run_dialog(dialog)
