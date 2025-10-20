#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
LogViewer - 高性能日志查看工具

这是一个基于PyQt5的日志查看工具原型，实现了基本的日志文件打开、查看、搜索和高亮功能。
"""

import sys
import os
import re
import datetime
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QTextEdit, QLineEdit, QPushButton, QFileDialog, QLabel,
                             QTabWidget, QSplitter, QComboBox, QCheckBox, QToolBar,
                             QAction, QStatusBar, QMenu, QMessageBox, QListWidget,
                             QDateEdit, QDateTimeEdit, QGroupBox, QInputDialog)
from PyQt5.QtGui import (QTextCharFormat, QColor, QTextCursor, QFont, QIcon, 
                         QSyntaxHighlighter, QTextDocument)
from PyQt5.QtCore import Qt, QRegExp, QThread, pyqtSignal, QSettings, QSize, QDate, QDateTime, QTime


class LogHighlighter(QSyntaxHighlighter):
    """日志语法高亮器，根据日志级别和模式自动高亮显示"""
    
    def __init__(self, parent=None):
        super(LogHighlighter, self).__init__(parent)
        self.highlighting_rules = []
        
        # 定义高亮规则
        debug_format = QTextCharFormat()
        debug_format.setForeground(QColor("#00FFFF"))
        self.highlighting_rules.append((QRegExp(r"\[DEBUG\]"), debug_format))
        
        info_format = QTextCharFormat()
        info_format.setForeground(QColor("#00FF00"))
        self.highlighting_rules.append((QRegExp(r"\[INFO\]"), info_format))
        
        warning_format = QTextCharFormat()
        warning_format.setForeground(QColor("#FFFF00"))
        self.highlighting_rules.append((QRegExp(r"\[WARNING\]"), warning_format))
        
        error_format = QTextCharFormat()
        error_format.setForeground(QColor("#FFA500"))
        self.highlighting_rules.append((QRegExp(r"\[ERROR\]"), error_format))
        
        fatal_format = QTextCharFormat()
        fatal_format.setForeground(QColor("#FF0000"))
        fatal_format.setFontWeight(QFont.Bold)
        self.highlighting_rules.append((QRegExp(r"\[FATAL\]"), fatal_format))
        
        # 时间戳高亮
        timestamp_format = QTextCharFormat()
        timestamp_format.setForeground(QColor("#ADD8E6"))
        self.highlighting_rules.append((QRegExp(r"\[\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z\]"), timestamp_format))
        
        # 代码位置高亮
        code_location_format = QTextCharFormat()
        code_location_format.setForeground(QColor("#BA55D3"))
        self.highlighting_rules.append((QRegExp(r"\[\w+\.\w+:\d+\]"), code_location_format))
    
    def highlightBlock(self, text):
        """实现高亮逻辑"""
        for pattern, format in self.highlighting_rules:
            expression = QRegExp(pattern)
            index = expression.indexIn(text)
            while index >= 0:
                length = expression.matchedLength()
                self.setFormat(index, length, format)
                index = expression.indexIn(text, index + length)


class SearchThread(QThread):
    """搜索线程，用于在后台执行搜索操作"""
    
    found_match = pyqtSignal(int, int)
    search_finished = pyqtSignal(int)
    
    def __init__(self, text, search_text, case_sensitive=False, regex=False):
        super(SearchThread, self).__init__()
        self.text = text
        self.search_text = search_text
        self.case_sensitive = case_sensitive
        self.regex = regex
        self.matches = []
        self.is_running = True
    
    def run(self):
        """执行搜索操作"""
        if not self.search_text:
            self.search_finished.emit(0)
            return
        
        if self.regex:
            try:
                if self.case_sensitive:
                    pattern = re.compile(self.search_text)
                else:
                    pattern = re.compile(self.search_text, re.IGNORECASE)
                
                for match in pattern.finditer(self.text):
                    if not self.is_running:
                        break
                    start, end = match.span()
                    self.matches.append((start, end))
                    self.found_match.emit(start, end - start)
            except re.error:
                # 正则表达式错误
                pass
        else:
            flags = 0 if self.case_sensitive else re.IGNORECASE
            start = 0
            while start < len(self.text):
                if not self.is_running:
                    break
                start = self.text.find(self.search_text, start, flags)
                if start == -1:
                    break
                self.matches.append((start, start + len(self.search_text)))
                self.found_match.emit(start, len(self.search_text))
                start += len(self.search_text)
        
        self.search_finished.emit(len(self.matches))
    
    def stop(self):
        """停止搜索"""
        self.is_running = False


class LogViewerTab(QWidget):
    """日志查看器标签页，每个标签页对应一个日志文件"""
    
    def __init__(self, parent=None):
        super(LogViewerTab, self).__init__(parent)
        self.file_path = ""
        self.file_name = ""
        self.search_thread = None
        self.current_match = -1
        self.matches = []
        self.log_entries = []  # 存储解析后的日志条目
        
        self.init_ui()
    
    def init_ui(self):
        """初始化用户界面"""
        layout = QVBoxLayout()
        
        # 创建搜索栏
        search_layout = QHBoxLayout()
        
        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("搜索...")
        self.search_input.returnPressed.connect(self.search_text)
        search_layout.addWidget(self.search_input)
        
        self.case_sensitive_checkbox = QCheckBox("区分大小写")
        self.case_sensitive_checkbox.setChecked(True)  # 默认开启区分大小写
        search_layout.addWidget(self.case_sensitive_checkbox)
        
        self.regex_checkbox = QCheckBox("正则表达式")
        self.regex_checkbox.setChecked(True)  # 默认开启正则表达式
        search_layout.addWidget(self.regex_checkbox)
        
        self.search_button = QPushButton("搜索")
        self.search_button.clicked.connect(self.search_text)
        search_layout.addWidget(self.search_button)
        
        self.prev_button = QPushButton("上一个")
        self.prev_button.clicked.connect(self.goto_prev_match)
        self.prev_button.setEnabled(False)
        search_layout.addWidget(self.prev_button)
        
        self.next_button = QPushButton("下一个")
        self.next_button.clicked.connect(self.goto_next_match)
        self.next_button.setEnabled(False)
        search_layout.addWidget(self.next_button)
        
        self.match_label = QLabel("0/0")
        search_layout.addWidget(self.match_label)
        
        layout.addLayout(search_layout)
        
        # 创建日志文本编辑器
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setLineWrapMode(QTextEdit.NoWrap)
        font = QFont("Monospace", 10)
        self.log_text.setFont(font)
        
        # 设置语法高亮器
        self.highlighter = LogHighlighter(self.log_text.document())
        
        layout.addWidget(self.log_text)
        
        # 创建过滤栏
        filter_layout = QHBoxLayout()
        
        self.filter_combo = QComboBox()
        self.filter_combo.addItem("全部")
        self.filter_combo.addItem("错误和致命错误")
        self.filter_combo.addItem("警告及以上")
        self.filter_combo.addItem("信息及以上")
        self.filter_combo.addItem("仅调试信息")
        self.filter_combo.currentIndexChanged.connect(self.apply_filter)
        filter_layout = QHBoxLayout()
        filter_layout.addWidget(QLabel("日志级别:"))
        filter_layout.addWidget(self.filter_combo)
        
        # 添加Category过滤
        filter_layout.addWidget(QLabel("Category:"))
        self.category_input = QLineEdit()
        self.category_input.setPlaceholderText("输入Category名称...")
        self.category_input.returnPressed.connect(self.apply_filters)
        filter_layout.addWidget(self.category_input)
        
        self.category_case_sensitive = QCheckBox("区分大小写")
        self.category_case_sensitive.setChecked(True)  # 默认开启区分大小写
        filter_layout.addWidget(self.category_case_sensitive)
        
        # 添加日期时间范围过滤
        date_filter_layout = QHBoxLayout()
        date_filter_layout.addWidget(QLabel("日期时间范围:"))
        
        # 起始日期时间
        self.start_date_time_edit = QDateTimeEdit()
        self.start_date_time_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.start_date_time_edit.setDateTime(QDateTime(QDate.currentDate().addDays(-7), QTime(0, 0, 0)))  # 默认为当前日期的前7天的00:00:00
        self.start_date_time_edit.setCalendarPopup(True)
        date_filter_layout.addWidget(self.start_date_time_edit)
        
        date_filter_layout.addWidget(QLabel("至"))
        
        # 结束日期时间
        self.end_date_time_edit = QDateTimeEdit()
        self.end_date_time_edit.setDisplayFormat("yyyy-MM-dd HH:mm:ss")
        self.end_date_time_edit.setDateTime(QDateTime(QDate.currentDate(), QTime(23, 59, 59)))  # 默认为当前日期的23:59:59
        self.end_date_time_edit.setCalendarPopup(True)
        date_filter_layout.addWidget(self.end_date_time_edit)
        
        # 启用日期时间过滤复选框
        self.enable_date_filter = QCheckBox("启用日期时间过滤")
        date_filter_layout.addWidget(self.enable_date_filter)
        
        # 日志条目分隔符设置
        log_entry_group = QGroupBox("日志条目分隔符")
        log_entry_layout = QVBoxLayout()
        
        # 启用自定义日志条目分隔符
        self.enable_custom_log_entry = QCheckBox("启用自定义日志条目分隔符")
        self.enable_custom_log_entry.stateChanged.connect(self.apply_filter)
        log_entry_layout.addWidget(self.enable_custom_log_entry)
        
        # 开始标识
        start_pattern_layout = QHBoxLayout()
        start_pattern_label = QLabel("开始标识:")
        self.log_entry_start_pattern = QLineEdit()
        self.log_entry_start_pattern.setPlaceholderText("例如: ^\\[\\d{4}-\\d{2}-\\d{2}")
        self.log_entry_start_pattern.textChanged.connect(self.apply_filter)
        start_pattern_layout.addWidget(start_pattern_label)
        start_pattern_layout.addWidget(self.log_entry_start_pattern)
        log_entry_layout.addLayout(start_pattern_layout)
        
        # 结束标识
        end_pattern_layout = QHBoxLayout()
        end_pattern_label = QLabel("结束标识:")
        self.log_entry_end_pattern = QLineEdit()
        self.log_entry_end_pattern.setPlaceholderText("留空表示下一个开始标识之前的所有内容")
        self.log_entry_end_pattern.textChanged.connect(self.apply_filter)
        end_pattern_layout.addWidget(end_pattern_label)
        end_pattern_layout.addWidget(self.log_entry_end_pattern)
        log_entry_layout.addLayout(end_pattern_layout)
        
        # 说明文本
        help_text = QLabel("提示: 使用正则表达式来匹配日志的开始和结束标识。如果结束标识为空，则认为下一个开始标识之前的所有内容都属于当前日志条目。")
        help_text.setWordWrap(True)
        log_entry_layout.addWidget(help_text)
        
        log_entry_group.setLayout(log_entry_layout)
        
        layout.addLayout(date_filter_layout)
        layout.addWidget(log_entry_group)
        
        # 自定义过滤
        filter_layout.addWidget(QLabel("自定义:"))
        self.filter_input = QLineEdit()
        self.filter_input.setPlaceholderText("自定义过滤...")
        self.filter_input.returnPressed.connect(self.apply_filters)
        filter_layout.addWidget(self.filter_input)
        
        self.filter_case_sensitive = QCheckBox("区分大小写")
        self.filter_case_sensitive.setChecked(True)  # 默认开启区分大小写
        filter_layout.addWidget(self.filter_case_sensitive)
        
        self.filter_button = QPushButton("应用过滤")
        self.filter_button.clicked.connect(self.apply_filters)
        filter_layout.addWidget(self.filter_button)
        
        self.clear_filter_button = QPushButton("清除过滤")
        self.clear_filter_button.clicked.connect(self.clear_filter)
        filter_layout.addWidget(self.clear_filter_button)
        
        layout.addLayout(filter_layout)
        
        # 多条件筛选组合
        multi_filter_group = QGroupBox("多条件筛选组合")
        multi_filter_layout = QVBoxLayout()
        
        # 筛选条件列表
        self.custom_filters = []  # 存储多个自定义筛选条件
        self.filter_widgets = []  # 存储筛选条件的UI组件
        
        # 筛选条件容器
        self.filters_container = QWidget()
        self.filters_layout = QVBoxLayout(self.filters_container)
        multi_filter_layout.addWidget(self.filters_container)
        
        # 添加筛选条件按钮
        add_filter_layout = QHBoxLayout()
        self.add_filter_button = QPushButton("添加筛选条件")
        self.add_filter_button.clicked.connect(self.add_custom_filter)
        add_filter_layout.addWidget(self.add_filter_button)
        
        # 逻辑操作选择
        add_filter_layout.addWidget(QLabel("条件关系:"))
        self.logic_combo = QComboBox()
        self.logic_combo.addItem("AND (且)")
        self.logic_combo.addItem("OR (或)")
        self.logic_combo.currentIndexChanged.connect(self.apply_filters)
        add_filter_layout.addWidget(self.logic_combo)
        
        # 清除所有自定义筛选条件
        self.clear_all_filters_button = QPushButton("清除所有条件")
        self.clear_all_filters_button.clicked.connect(self.clear_all_custom_filters)
        add_filter_layout.addWidget(self.clear_all_filters_button)
        
        multi_filter_layout.addLayout(add_filter_layout)
        multi_filter_group.setLayout(multi_filter_layout)
        layout.addWidget(multi_filter_group)
        
        self.setLayout(layout)
        
        # 存储原始日志内容
        self.original_log_content = ""
    
    def load_file(self, file_path):
        """加载日志文件"""
        try:
            # 尝试不同的编码方式打开文件
            encodings = ['utf-8', 'gbk', 'latin1', 'utf-16']
            content = None
            used_encoding = None
            
            for encoding in encodings:
                try:
                    with open(file_path, 'r', encoding=encoding) as f:
                        content = f.read()
                    used_encoding = encoding
                    break
                except UnicodeDecodeError:
                    continue
            
            if content is None:
                QMessageBox.critical(self, "错误", "无法解码文件，请检查文件编码。")
                return False
            
            self.file_path = file_path
            self.file_name = os.path.basename(file_path)
            self.original_log_content = content
            self.log_text.setPlainText(content)
            
            # 解析日志条目
            self.parse_log_entries()
            
            # 设置语法高亮
            self.highlighter = LogHighlighter(self.log_text.document())
            
            return True
        except Exception as e:
            QMessageBox.critical(self, "错误", f"无法打开文件: {str(e)}")
            return False
            
    def parse_log_entries(self):
        """根据用户设置的分隔符解析日志条目"""
        # 如果没有启用自定义日志条目分隔符，则不进行解析
        if not self.enable_custom_log_entry.isChecked():
            self.log_entries = []
            return
            
        start_pattern = self.log_entry_start_pattern.text().strip()
        end_pattern = self.log_entry_end_pattern.text().strip()
        
        if not start_pattern:
            # 如果没有设置开始标识，则不进行解析
            self.log_entries = []
            return
            
        try:
            start_regex = re.compile(start_pattern)
            end_regex = re.compile(end_pattern) if end_pattern else None
            
            content_lines = self.original_log_content.splitlines()
            self.log_entries = []
            
            current_entry = []
            in_entry = False
            
            for line in content_lines:
                # 检查是否匹配开始标识
                if start_regex.search(line):
                    # 如果已经在一个条目中，保存当前条目并开始新条目
                    if in_entry and current_entry:
                        self.log_entries.append("\n".join(current_entry))
                        current_entry = []
                    
                    # 开始新条目
                    current_entry.append(line)
                    in_entry = True
                # 检查是否匹配结束标识
                elif end_regex and end_regex.search(line) and in_entry:
                    current_entry.append(line)
                    self.log_entries.append("\n".join(current_entry))
                    current_entry = []
                    in_entry = False
                # 如果在条目中，添加行到当前条目
                elif in_entry:
                    current_entry.append(line)
            
            # 添加最后一个条目（如果有）
            if in_entry and current_entry:
                self.log_entries.append("\n".join(current_entry))
                
        except re.error as e:
            QMessageBox.warning(self, "警告", f"无效的正则表达式: {str(e)}")
            self.log_entries = []
    
    def search_text(self):
        """搜索文本"""
        search_text = self.search_input.text()
        if not search_text:
            return
        
        # 停止之前的搜索线程
        if self.search_thread and self.search_thread.isRunning():
            self.search_thread.stop()
            self.search_thread.wait()
        
        # 清除之前的搜索结果
        self.matches = []
        self.current_match = -1
        self.match_label.setText("0/0")
        self.prev_button.setEnabled(False)
        self.next_button.setEnabled(False)
        
        # 创建并启动新的搜索线程
        self.search_thread = SearchThread(
            self.log_text.toPlainText(),
            search_text,
            self.case_sensitive_checkbox.isChecked(),
            self.regex_checkbox.isChecked()
        )
        self.search_thread.found_match.connect(self.highlight_match)
        self.search_thread.search_finished.connect(self.search_completed)
        self.search_thread.start()
    
    def highlight_match(self, position, length):
        """高亮匹配的文本"""
        self.matches.append((position, length))
    
    def search_completed(self, count):
        """搜索完成后的处理"""
        self.match_label.setText(f"0/{count}")
        self.prev_button.setEnabled(count > 0)
        self.next_button.setEnabled(count > 0)
        
        if count > 0:
            self.goto_next_match()
    
    def goto_next_match(self):
        """跳转到下一个匹配项"""
        if not self.matches:
            return
        
        self.current_match = (self.current_match + 1) % len(self.matches)
        position, length = self.matches[self.current_match]
        
        # 设置光标位置并选中匹配的文本
        cursor = self.log_text.textCursor()
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, length)
        self.log_text.setTextCursor(cursor)
        self.log_text.ensureCursorVisible()
        
        # 更新匹配标签
        self.match_label.setText(f"{self.current_match + 1}/{len(self.matches)}")
    
    def goto_prev_match(self):
        """跳转到上一个匹配项"""
        if not self.matches:
            return
        
        self.current_match = (self.current_match - 1) % len(self.matches)
        position, length = self.matches[self.current_match]
        
        # 设置光标位置并选中匹配的文本
        cursor = self.log_text.textCursor()
        cursor.setPosition(position)
        cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, length)
        self.log_text.setTextCursor(cursor)
        self.log_text.ensureCursorVisible()
        
        # 更新匹配标签
        self.match_label.setText(f"{self.current_match + 1}/{len(self.matches)}")
    
    def apply_filter(self):
        """应用预设过滤器"""
        # 如果启用了自定义日志条目分隔符，先解析日志条目
        if self.enable_custom_log_entry.isChecked():
            self.parse_log_entries()
        # 调用整合的过滤方法
        self.apply_filters()
    
    def apply_filters(self):
        """应用所有过滤条件"""
        # 获取各种过滤条件
        filter_index = self.filter_combo.currentIndex()
        category_text = self.category_input.text().strip()
        custom_filter_text = self.filter_input.text().strip()
        date_filter_enabled = self.enable_date_filter.isChecked()
        
        # 获取多个自定义筛选条件
        custom_filters = []
        for filter_data in self.custom_filters:
            filter_type = filter_data['type_combo'].currentText()
            filter_text = filter_data['input'].text().strip()
            case_sensitive = filter_data['case_sensitive'].isChecked()
            if filter_text:
                custom_filters.append({
                    'type': filter_type,
                    'text': filter_text,
                    'case_sensitive': case_sensitive
                })
        
        # 获取组合逻辑
        logic_operator = self.logic_combo.currentText()
        
        # 如果没有任何过滤条件，恢复原始内容并返回
        if (filter_index == 0 and not category_text and not custom_filter_text and 
            not date_filter_enabled and not custom_filters):
            self.log_text.setPlainText(self.original_log_content)
            return
        
        # 构建日志级别过滤模式
        level_pattern = None
        if filter_index == 1:  # 错误和致命错误
            level_pattern = r"\[(ERROR|FATAL)\]"
        elif filter_index == 2:  # 警告及以上
            level_pattern = r"\[(WARNING|ERROR|FATAL)\]"
        elif filter_index == 3:  # 信息及以上
            level_pattern = r"\[(INFO|WARNING|ERROR|FATAL)\]"
        elif filter_index == 4:  # 仅调试信息
            level_pattern = r"\[DEBUG\]"
        
        # 构建Category过滤模式
        category_pattern = None
        if category_text:
            category_pattern = r"\[" + re.escape(category_text) + r"\]"
        
        # 构建自定义过滤模式（保持向后兼容）
        custom_pattern = None
        if custom_filter_text:
            custom_pattern = re.escape(custom_filter_text)
        
        # 获取日期时间范围
        start_datetime = None
        end_datetime = None
        if date_filter_enabled:
            start_datetime = self.start_date_time_edit.dateTime().toPyDateTime()
            end_datetime = self.end_date_time_edit.dateTime().toPyDateTime()
        
        # 应用组合过滤
        self.apply_combined_filters(level_pattern, category_pattern, custom_pattern, 
                                  start_datetime, end_datetime, custom_filters, logic_operator)
    
    def add_custom_filter(self):
        """添加一个新的自定义筛选条件"""
        filter_widget = QWidget()
        filter_layout = QHBoxLayout(filter_widget)
        filter_layout.setContentsMargins(0, 0, 0, 0)
        
        # 筛选类型选择
        filter_type_combo = QComboBox()
        filter_type_combo.addItem("文本包含")
        filter_type_combo.addItem("正则表达式")
        filter_type_combo.addItem("日志级别")
        filter_layout.addWidget(filter_type_combo)
        
        # 筛选内容输入
        filter_input = QLineEdit()
        filter_input.setPlaceholderText("输入筛选内容...")
        filter_input.textChanged.connect(self.apply_filters)
        filter_layout.addWidget(filter_input)
        
        # 区分大小写选项
        case_sensitive = QCheckBox("区分大小写")
        case_sensitive.setChecked(True)  # 默认开启区分大小写
        case_sensitive.stateChanged.connect(self.apply_filters)
        filter_layout.addWidget(case_sensitive)
        
        # 删除按钮
        delete_button = QPushButton("删除")
        delete_button.clicked.connect(lambda: self.remove_custom_filter(filter_widget))
        filter_layout.addWidget(delete_button)
        
        # 存储筛选条件数据
        filter_data = {
            'widget': filter_widget,
            'type_combo': filter_type_combo,
            'input': filter_input,
            'case_sensitive': case_sensitive
        }
        
        self.custom_filters.append(filter_data)
        self.filter_widgets.append(filter_widget)
        self.filters_layout.addWidget(filter_widget)
        
        # 连接类型变化事件
        filter_type_combo.currentIndexChanged.connect(self.apply_filters)
    
    def remove_custom_filter(self, widget):
        """删除指定的筛选条件"""
        # 从列表中移除
        for i, filter_data in enumerate(self.custom_filters):
            if filter_data['widget'] == widget:
                self.custom_filters.pop(i)
                break
        
        if widget in self.filter_widgets:
            self.filter_widgets.remove(widget)
        
        # 从布局中移除并删除widget
        self.filters_layout.removeWidget(widget)
        widget.deleteLater()
        
        # 重新应用筛选
        self.apply_filters()
    
    def clear_all_custom_filters(self):
        """清除所有自定义筛选条件"""
        # 删除所有筛选条件widget
        for widget in self.filter_widgets:
            self.filters_layout.removeWidget(widget)
            widget.deleteLater()
        
        # 清空列表
        self.custom_filters.clear()
        self.filter_widgets.clear()
        
        # 重新应用筛选
        self.apply_filters()
    
    def apply_combined_filters(self, level_pattern, category_pattern, custom_pattern, start_datetime=None, end_datetime=None, custom_filters=None, logic_operator="AND"):
        """应用组合过滤模式"""
        try:
            # 如果启用了自定义日志条目分隔符并且已解析日志条目
            if self.enable_custom_log_entry.isChecked() and self.log_entries:
                filtered_entries = []
                
                for entry in self.log_entries:
                    # 检查是否满足所有指定的过滤条件
                    match = True
                    
                    # 日志级别过滤始终不区分大小写
                    if level_pattern and not re.search(level_pattern, entry, re.IGNORECASE):
                        match = False
                    
                    # Category过滤根据用户选择决定是否区分大小写
                    if category_pattern:
                        if self.category_case_sensitive.isChecked():
                            if not re.search(category_pattern, entry):
                                match = False
                        else:
                            if not re.search(category_pattern, entry, re.IGNORECASE):
                                match = False
                    
                    # 自定义过滤根据用户选择决定是否区分大小写
                    if custom_pattern:
                        if self.filter_case_sensitive.isChecked():
                            if not re.search(custom_pattern, entry):
                                match = False
                        else:
                            if not re.search(custom_pattern, entry, re.IGNORECASE):
                                match = False
                    
                    # 日期时间范围过滤
                    if start_datetime and end_datetime:
                        # 尝试从条目中提取日期时间
                        # 首先尝试匹配带有时间的格式 [YYYY-MM-DD HH:MM:SS]
                        datetime_match = re.search(r'\[(\d{4}-\d{2}-\d{2})[\sT](\d{2}:\d{2}:\d{2})', entry)
                        if datetime_match:
                            try:
                                log_date_str = datetime_match.group(1)
                                log_time_str = datetime_match.group(2)
                                log_datetime_str = f"{log_date_str} {log_time_str}"
                                log_datetime = datetime.datetime.strptime(log_datetime_str, '%Y-%m-%d %H:%M:%S')
                                
                                # 检查日期时间是否在范围内
                                if log_datetime < start_datetime or log_datetime > end_datetime:
                                    match = False
                            except ValueError:
                                # 日期时间解析错误，尝试只解析日期部分
                                try:
                                    log_date = datetime.datetime.strptime(log_date_str, '%Y-%m-%d').date()
                                    log_datetime = datetime.datetime.combine(log_date, datetime.time(0, 0, 0))
                                    
                                    # 如果只有日期，则检查日期是否在范围内的日期部分
                                    if (log_datetime.date() < start_datetime.date() or 
                                        log_datetime.date() > end_datetime.date()):
                                        match = False
                                except ValueError:
                                    # 日期解析也错误，不过滤该条目
                                    pass
                        else:
                            # 尝试只匹配日期部分 [YYYY-MM-DD]
                            date_match = re.search(r'\[(\d{4}-\d{2}-\d{2})', entry)
                            if date_match:
                                try:
                                    log_date_str = date_match.group(1)
                                    log_date = datetime.datetime.strptime(log_date_str, '%Y-%m-%d').date()
                                    log_datetime = datetime.datetime.combine(log_date, datetime.time(0, 0, 0))
                                    
                                    # 如果只有日期，则检查日期是否在范围内的日期部分
                                    if (log_datetime.date() < start_datetime.date() or 
                                        log_datetime.date() > end_datetime.date()):
                                        match = False
                                except ValueError:
                                    # 日期解析错误，不过滤该条目
                                    pass
                            else:
                                # 没有找到日期时间，根据配置决定是否保留
                                # 这里选择保留没有日期时间的条目，可以根据需求调整
                                pass
                    
                    # 多个自定义筛选条件处理
                    if custom_filters:
                        custom_matches = []
                        for custom_filter in custom_filters:
                            filter_type = custom_filter['type']
                            filter_text = custom_filter['text']
                            case_sensitive = custom_filter['case_sensitive']
                            
                            custom_match = False
                            if filter_type == "文本包含":
                                if case_sensitive:
                                    custom_match = filter_text in entry
                                else:
                                    custom_match = filter_text.lower() in entry.lower()
                            elif filter_type == "正则表达式":
                                try:
                                    if case_sensitive:
                                        custom_match = bool(re.search(filter_text, entry))
                                    else:
                                        custom_match = bool(re.search(filter_text, entry, re.IGNORECASE))
                                except re.error:
                                    custom_match = False
                            elif filter_type == "日志级别":
                                level_pattern_custom = r"\[" + re.escape(filter_text.upper()) + r"\]"
                                custom_match = bool(re.search(level_pattern_custom, entry, re.IGNORECASE))
                            
                            custom_matches.append(custom_match)
                        
                        # 根据逻辑操作符组合结果
                        if logic_operator.startswith("AND"):
                            # AND逻辑：所有基础筛选条件和所有自定义筛选条件都必须满足
                            match = match and all(custom_matches)
                        else:  # OR
                            # OR逻辑：基础筛选条件或任意一个自定义筛选条件满足即可
                            # 如果没有基础筛选条件，只看自定义条件
                            if not level_pattern and not category_pattern and not custom_pattern and not (start_datetime and end_datetime):
                                match = any(custom_matches)
                            else:
                                match = match or any(custom_matches)
                    
                    if match:
                        filtered_entries.append(entry)
                
                self.log_text.setPlainText("\n\n".join(filtered_entries))
            else:
                # 如果没有启用自定义日志条目分隔符，按行过滤
                filtered_lines = []
                
                for line in self.original_log_content.splitlines():
                    # 检查是否满足所有指定的过滤条件
                    match = True
                    
                    # 日志级别过滤始终不区分大小写
                    if level_pattern and not re.search(level_pattern, line, re.IGNORECASE):
                        match = False
                    
                    # Category过滤根据用户选择决定是否区分大小写
                    if category_pattern:
                        if self.category_case_sensitive.isChecked():
                            if not re.search(category_pattern, line):
                                match = False
                        else:
                            if not re.search(category_pattern, line, re.IGNORECASE):
                                match = False
                    
                    # 自定义过滤根据用户选择决定是否区分大小写
                    if custom_pattern:
                        if self.filter_case_sensitive.isChecked():
                            if not re.search(custom_pattern, line):
                                match = False
                        else:
                            if not re.search(custom_pattern, line, re.IGNORECASE):
                                match = False
                    
                    # 日期时间范围过滤
                    if start_datetime and end_datetime:
                        # 尝试从行中提取日期时间
                        # 首先尝试匹配带有时间的格式 [YYYY-MM-DD HH:MM:SS]
                        datetime_match = re.search(r'\[(\d{4}-\d{2}-\d{2})[\sT](\d{2}:\d{2}:\d{2})', line)
                        if datetime_match:
                            try:
                                log_date_str = datetime_match.group(1)
                                log_time_str = datetime_match.group(2)
                                log_datetime_str = f"{log_date_str} {log_time_str}"
                                log_datetime = datetime.datetime.strptime(log_datetime_str, '%Y-%m-%d %H:%M:%S')
                                
                                # 检查日期时间是否在范围内
                                if log_datetime < start_datetime or log_datetime > end_datetime:
                                    match = False
                            except ValueError:
                                # 日期时间解析错误，尝试只解析日期部分
                                try:
                                    log_date = datetime.datetime.strptime(log_date_str, '%Y-%m-%d').date()
                                    log_datetime = datetime.datetime.combine(log_date, datetime.time(0, 0, 0))
                                    
                                    # 如果只有日期，则检查日期是否在范围内的日期部分
                                    if (log_datetime.date() < start_datetime.date() or 
                                        log_datetime.date() > end_datetime.date()):
                                        match = False
                                except ValueError:
                                    # 日期解析也错误，不过滤该行
                                    pass
                        else:
                            # 尝试只匹配日期部分 [YYYY-MM-DD]
                            date_match = re.search(r'\[(\d{4}-\d{2}-\d{2})', line)
                            if date_match:
                                try:
                                    log_date_str = date_match.group(1)
                                    log_date = datetime.datetime.strptime(log_date_str, '%Y-%m-%d').date()
                                    log_datetime = datetime.datetime.combine(log_date, datetime.time(0, 0, 0))
                                    
                                    # 如果只有日期，则检查日期是否在范围内的日期部分
                                    if (log_datetime.date() < start_datetime.date() or 
                                        log_datetime.date() > end_datetime.date()):
                                        match = False
                                except ValueError:
                                    # 日期解析错误，不过滤该行
                                    pass
                            else:
                                # 没有找到日期时间，根据配置决定是否保留
                                # 这里选择保留没有日期时间的行，可以根据需求调整
                                pass
                    
                    # 多个自定义筛选条件处理
                    if custom_filters:
                        custom_matches = []
                        for custom_filter in custom_filters:
                            filter_type = custom_filter['type']
                            filter_text = custom_filter['text']
                            case_sensitive = custom_filter['case_sensitive']
                            
                            custom_match = False
                            if filter_type == "文本包含":
                                if case_sensitive:
                                    custom_match = filter_text in line
                                else:
                                    custom_match = filter_text.lower() in line.lower()
                            elif filter_type == "正则表达式":
                                try:
                                    if case_sensitive:
                                        custom_match = bool(re.search(filter_text, line))
                                    else:
                                        custom_match = bool(re.search(filter_text, line, re.IGNORECASE))
                                except re.error:
                                    custom_match = False
                            elif filter_type == "日志级别":
                                level_pattern_custom = r"\[" + re.escape(filter_text.upper()) + r"\]"
                                custom_match = bool(re.search(level_pattern_custom, line, re.IGNORECASE))
                            
                            custom_matches.append(custom_match)
                        
                        # 根据逻辑操作符组合结果
                        if logic_operator.startswith("AND"):
                            # AND逻辑：所有基础筛选条件和所有自定义筛选条件都必须满足
                            match = match and all(custom_matches)
                        else:  # OR
                            # OR逻辑：基础筛选条件或任意一个自定义筛选条件满足即可
                            # 如果没有基础筛选条件，只看自定义条件
                            if not level_pattern and not category_pattern and not custom_pattern and not (start_datetime and end_datetime):
                                match = any(custom_matches)
                            else:
                                match = match or any(custom_matches)
                    
                    if match:
                        filtered_lines.append(line)
                
                self.log_text.setPlainText("\n".join(filtered_lines))
        except re.error as e:
            QMessageBox.warning(self, "警告", f"无效的过滤表达式: {str(e)}")
    
    def apply_filter_pattern(self, pattern):
        """应用单一过滤模式（保留用于兼容）"""
        try:
            regex = re.compile(pattern, re.IGNORECASE)
            filtered_lines = []
            
            for line in self.original_log_content.splitlines():
                if regex.match(line):
                    filtered_lines.append(line)
            
            self.log_text.setPlainText("\n".join(filtered_lines))
        except re.error:
            QMessageBox.warning(self, "警告", "无效的过滤表达式")
    
    def clear_filter(self):
        """清除过滤器"""
        self.filter_combo.setCurrentIndex(0)
        self.filter_input.clear()
        self.category_input.clear()
        self.category_case_sensitive.setChecked(False)
        self.filter_case_sensitive.setChecked(False)
        # 重置日期时间过滤
        self.enable_date_filter.setChecked(False)
        self.start_date_time_edit.setDateTime(QDateTime(QDate.currentDate().addDays(-7), QTime(0, 0, 0)))
        self.end_date_time_edit.setDateTime(QDateTime(QDate.currentDate(), QTime(23, 59, 59)))
        # 重置日志条目分隔符设置
        self.enable_custom_log_entry.setChecked(False)
        self.log_entry_start_pattern.clear()
        self.log_entry_end_pattern.clear()
        self.log_text.setPlainText(self.original_log_content)


class LogViewerMainWindow(QMainWindow):
    """日志查看器主窗口"""
    
    def __init__(self):
        super(LogViewerMainWindow, self).__init__()
        self.settings = QSettings("LogViewer", "LogViewer")
        self.init_ui()
        self.load_settings()
    
    def init_ui(self):
        """初始化用户界面"""
        self.setWindowTitle("LogViewer - 日志查看工具")
        self.setGeometry(100, 100, 1200, 800)
        
        # 创建中央部件
        self.central_widget = QWidget()
        self.setCentralWidget(self.central_widget)
        
        # 创建主布局
        main_layout = QVBoxLayout(self.central_widget)
        
        # 创建标签页控件
        self.tab_widget = QTabWidget()
        self.tab_widget.setTabsClosable(True)
        self.tab_widget.tabCloseRequested.connect(self.close_tab)
        main_layout.addWidget(self.tab_widget)
        
        # 创建菜单栏
        self.create_menu_bar()
        
        # 创建工具栏
        self.create_tool_bar()
        
        # 创建状态栏
        self.status_bar = QStatusBar()
        self.setStatusBar(self.status_bar)
        self.status_bar.showMessage("就绪")
    
    def create_menu_bar(self):
        """创建菜单栏"""
        menu_bar = self.menuBar()
        
        # 文件菜单
        file_menu = menu_bar.addMenu("文件")
        
        open_action = QAction("打开", self)
        open_action.setShortcut("Ctrl+O")
        open_action.triggered.connect(self.open_file)
        file_menu.addAction(open_action)
        
        close_action = QAction("关闭当前标签", self)
        close_action.setShortcut("Ctrl+W")
        close_action.triggered.connect(self.close_current_tab)
        file_menu.addAction(close_action)
        
        file_menu.addSeparator()
        
        exit_action = QAction("退出", self)
        exit_action.setShortcut("Ctrl+Q")
        exit_action.triggered.connect(self.close)
        file_menu.addAction(exit_action)
        
        # 编辑菜单
        edit_menu = menu_bar.addMenu("编辑")
        
        find_action = QAction("查找", self)
        find_action.setShortcut("Ctrl+F")
        find_action.triggered.connect(self.focus_search)
        edit_menu.addAction(find_action)
        
        # 视图菜单
        view_menu = menu_bar.addMenu("视图")
        
        wrap_action = QAction("自动换行", self)
        wrap_action.setCheckable(True)
        wrap_action.triggered.connect(self.toggle_word_wrap)
        view_menu.addAction(wrap_action)
        
        # 帮助菜单
        help_menu = menu_bar.addMenu("帮助")
        
        about_action = QAction("关于", self)
        about_action.triggered.connect(self.show_about)
        help_menu.addAction(about_action)
    
    def create_tool_bar(self):
        """创建工具栏"""
        tool_bar = QToolBar("主工具栏")
        tool_bar.setIconSize(QSize(16, 16))
        self.addToolBar(tool_bar)
        
        open_action = QAction("打开", self)
        open_action.triggered.connect(self.open_file)
        tool_bar.addAction(open_action)
        
        tool_bar.addSeparator()
        
        find_action = QAction("查找", self)
        find_action.triggered.connect(self.focus_search)
        tool_bar.addAction(find_action)
    
    def open_file(self):
        """打开日志文件"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "打开日志文件", "", "日志文件 (*.log *.txt);;所有文件 (*.*)"
        )
        
        if file_path:
            self.load_file(file_path)
    
    def load_file(self, file_path):
        """加载日志文件到新标签页"""
        # 检查文件是否已经打开
        for i in range(self.tab_widget.count()):
            tab = self.tab_widget.widget(i)
            if tab.file_path == file_path:
                self.tab_widget.setCurrentIndex(i)
                return
        
        # 创建新标签页
        tab = LogViewerTab()
        if tab.load_file(file_path):
            self.tab_widget.addTab(tab, os.path.basename(file_path))
            self.tab_widget.setCurrentWidget(tab)
            self.status_bar.showMessage(f"已加载文件: {file_path}")
    
    def close_tab(self, index):
        """关闭标签页"""
        self.tab_widget.removeTab(index)
    
    def close_current_tab(self):
        """关闭当前标签页"""
        current_index = self.tab_widget.currentIndex()
        if current_index >= 0:
            self.close_tab(current_index)
    
    def focus_search(self):
        """聚焦到搜索框"""
        current_tab = self.tab_widget.currentWidget()
        if current_tab:
            current_tab.search_input.setFocus()
    
    def toggle_word_wrap(self, checked):
        """切换自动换行"""
        current_tab = self.tab_widget.currentWidget()
        if current_tab:
            if checked:
                current_tab.log_text.setLineWrapMode(QTextEdit.WidgetWidth)
            else:
                current_tab.log_text.setLineWrapMode(QTextEdit.NoWrap)
    
    def show_about(self):
        """显示关于对话框"""
        QMessageBox.about(
            self,
            "关于 LogViewer",
            "LogViewer 1.0\n\n"
            "一款高性能的日志查看工具，支持大文件、搜索、过滤和高亮功能。\n\n"
            "© 2023 LogViewer 团队"
        )
    
    def save_settings(self):
        """保存应用设置"""
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("windowState", self.saveState())
    
    def load_settings(self):
        """加载应用设置"""
        if self.settings.contains("geometry"):
            self.restoreGeometry(self.settings.value("geometry"))
        if self.settings.contains("windowState"):
            self.restoreState(self.settings.value("windowState"))
    
    def closeEvent(self, event):
        """关闭事件处理"""
        self.save_settings()
        event.accept()


def main():
    """主函数"""
    app = QApplication(sys.argv)
    app.setStyle("Fusion")  # 使用 Fusion 风格
    
    # 设置深色主题
    palette = app.palette()
    palette.setColor(palette.Window, QColor(53, 53, 53))
    palette.setColor(palette.WindowText, QColor(255, 255, 255))
    palette.setColor(palette.Base, QColor(40, 40, 40))
    palette.setColor(palette.AlternateBase, QColor(53, 53, 53))
    palette.setColor(palette.ToolTipBase, QColor(42, 130, 218))
    palette.setColor(palette.ToolTipText, QColor(255, 255, 255))
    palette.setColor(palette.Text, QColor(255, 255, 255))
    palette.setColor(palette.Button, QColor(53, 53, 53))
    palette.setColor(palette.ButtonText, QColor(255, 255, 255))
    palette.setColor(palette.BrightText, QColor(255, 0, 0))
    palette.setColor(palette.Link, QColor(42, 130, 218))
    palette.setColor(palette.Highlight, QColor(42, 130, 218))
    palette.setColor(palette.HighlightedText, QColor(33, 33, 33))
    app.setPalette(palette)
    
    main_window = LogViewerMainWindow()
    main_window.show()
    
    # 如果有命令行参数，尝试打开文件
    if len(sys.argv) > 1:
        file_path = sys.argv[1]
        if os.path.isfile(file_path):
            main_window.load_file(file_path)
    
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()