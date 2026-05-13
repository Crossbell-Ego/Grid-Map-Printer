import cv2
import numpy as np
import tkinter as tk
from tkinter import simpledialog
from datetime import datetime

# 1. 讀取地圖檔案
file_path = 'map01_edited.pgm'
img = cv2.imread(file_path, cv2.IMREAD_GRAYSCALE)

if img is None:
    print(f"錯誤: 找不到檔案 {file_path}")
    exit()

# 配置參數
scale_factor = 8
sidebar_width = 300
resolution = 4000 / 80  # 50 mm/pixel

# 狀態變數
drawing = False
ix, iy = -1, -1
cx, cy = -1, -1
draw_color = 0
draw_mode = 'line'
target_len_px = None
rotation_angle = 0      # 旋轉角度 (度)
line_thickness = 1      # 線條粗細 (像素)
request_mm_input = False
history = []            # 歷史紀錄 (用於 Undo)
measure_start = None    # 測量起點
last_measure_dist = 0   # 最後一次測量結果 (mm)
running = True          # 執行狀態

# 初始化隱藏的 Tkinter root
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)  # 確保對話框出現在最前面

# UI 區域定義 (按鈕位置)
buttons = {
    'line':   {'pos': (20, 80, 280, 120), 'label': '1. LINE MODE'},
    'square': {'pos': (20, 130, 280, 170), 'label': '2. SQUARE MODE'},
    'measure':{'pos': (20, 180, 280, 220), 'label': 'T. MEASURE MODE'},
    
    'black':  {'pos': (20, 260, 280, 300), 'label': '3. BLACK (OBJ)'},
    'white':  {'pos': (20, 310, 280, 350), 'label': '4. WHITE (FREE)'},
    'mm':     {'pos': (20, 360, 280, 400), 'label': 'M. SET MM SIZE'},
    
    'save':   {'pos': (20, 440, 280, 480), 'label': 'S. SAVE MAP'},
    'exit':   {'pos': (20, 490, 280, 530), 'label': 'Q. EXIT'},
}

def get_mm_input():
    val = simpledialog.askfloat("輸入尺寸", "請輸入長度/邊長 (mm):", minvalue=0)
    return val

def draw_sidebar(canvas):
    # 背景
    cv2.rectangle(canvas, (img.shape[1] * scale_factor, 0), (canvas.shape[1], canvas.shape[0]), (240, 240, 240), -1)
    cv2.line(canvas, (img.shape[1] * scale_factor, 0), (img.shape[1] * scale_factor, canvas.shape[0]), (180, 180, 180), 2)
    
    # 標題
    cv2.putText(canvas, "MAP EDITOR PRO", (img.shape[1] * scale_factor + 30, 50), 
                cv2.FONT_HERSHEY_DUPLEX, 0.7, (50, 50, 50), 2)

    # 繪製按鈕
    for key, btn in buttons.items():
        x1, y1, x2, y2 = btn['pos']
        # 偏移到 sidebar 區域
        x1 += img.shape[1] * scale_factor
        x2 += img.shape[1] * scale_factor
        
        # 判斷是否為當前選中狀態
        is_selected = False
        if key == draw_mode: 
            is_selected = True
        elif key == 'black' and draw_color == 0 and draw_mode in ['line', 'square']: 
            is_selected = True
        elif key == 'white' and draw_color == 255 and draw_mode in ['line', 'square']: 
            is_selected = True
        
        color = (100, 200, 100) if is_selected else (200, 200, 200)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), color, -1)
        cv2.rectangle(canvas, (x1, y1), (x2, y2), (100, 100, 100), 2)
        cv2.putText(canvas, btn['label'], (x1 + 15, y1 + 28), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 1)

    # 狀態資訊 (精簡版)
    status_y = 545
    sx = img.shape[1] * scale_factor + 25
    cv2.putText(canvas, f"Angle: {rotation_angle} deg", (sx, status_y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (50, 50, 50), 1)
    
    offset = 25
    if draw_mode == 'line':
        cv2.putText(canvas, f"Thickness: {line_thickness} px", (sx, status_y + offset), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (50, 50, 50), 1)
        offset += 25
        
    len_text = f"{target_len_px * resolution:.0f} mm" if target_len_px else "FREE"
    cv2.putText(canvas, f"Fixed: {len_text}", (sx, status_y + offset), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (50, 50, 50), 1)
    offset += 25
    
    # 顯示測量結果
    cv2.putText(canvas, f"Measured: {last_measure_dist:.1f} mm", (sx, status_y + offset), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 100, 0), 1)

def draw_callback(event, x, y, flags, param):
    global ix, iy, cx, cy, drawing, img, draw_color, draw_mode, target_len_px, rotation_angle, line_thickness, measure_start, last_measure_dist

    map_w = img.shape[1] * scale_factor
    
    # 處理滾輪 (統一控制旋轉)
    if event == cv2.EVENT_MOUSEWHEEL:
        step = 90 if flags & cv2.EVENT_FLAG_SHIFTKEY else 5
        if flags > 0: rotation_angle += step
        else: rotation_angle -= step
        rotation_angle %= 360
        return
    
    # 處理 Sidebar 點擊
    if event == cv2.EVENT_LBUTTONDOWN and x >= map_w:
        sx = x - map_w
        for key, btn in buttons.items():
            x1, y1, x2, y2 = btn['pos']
            if x1 <= sx <= x2 and y1 <= y <= y2:
                handle_action(key)
        return

    # 處理地圖繪製 (蓋印章模式)
    if x < map_w:
        # 使用浮點數座標以支援子像素定位
        real_x, real_y = x / scale_factor, y / scale_factor
        cx, cy = real_x, real_y
        
        if event == cv2.EVENT_LBUTTONDOWN:
            if draw_mode == 'measure':
                if measure_start is None:
                    measure_start = (cx, cy)
                else:
                    d_px = np.sqrt((cx-measure_start[0])**2 + (cy-measure_start[1])**2)
                    last_measure_dist = d_px * resolution
                    print(f"測量結果：{last_measure_dist:.1f} mm")
                    measure_start = None
                return

            save_history()
            length = target_len_px if target_len_px else 50.0
            
            if draw_mode == 'line':
                # 以滑鼠為中心計算對稱的起點與終點 (保持浮點數直到繪製)
                r = rotation_angle * np.pi / 180
                half_len = length / 2
                fx1, fy1 = cx - half_len * np.cos(r), cy - half_len * np.sin(r)
                fx2, fy2 = cx + half_len * np.cos(r), cy + half_len * np.sin(r)
                
                x1, y1 = int(np.round(fx1)), int(np.round(fy1))
                x2, y2 = int(np.round(fx2)), int(np.round(fy2))
                cv2.line(img, (x1, y1), (x2, y2), (draw_color), line_thickness)
                
            elif draw_mode == 'square':
                corners = get_rotated_square((cx, cy), length, rotation_angle)
                # 繪製到低解析度地圖時再轉為整數
                int_corners = np.round(corners).astype(np.int32)
                cv2.fillPoly(img, [int_corners], (draw_color))

def get_rotated_square(center, side, angle):
    # 計算正方形四個角點 (保持浮點數以確保精確度)
    cx, cy = center
    r = angle * np.pi / 180
    s = side / 2
    corners = np.array([
        [-s, -s], [s, -s], [s, s], [-s, s]
    ])
    # 旋轉矩陣
    rot_matrix = np.array([
        [np.cos(r), -np.sin(r)],
        [np.sin(r), np.cos(r)]
    ])
    rotated_corners = np.dot(corners, rot_matrix.T) + [cx, cy]
    return rotated_corners

def save_history():
    global img, history
    history.append(img.copy())
    if len(history) > 20:
        history.pop(0)

def handle_action(action):
    global draw_mode, draw_color, target_len_px, img, request_mm_input, measure_start, running
    if action == 'line': draw_mode = 'line'; measure_start = None
    elif action == 'square': draw_mode = 'square'; measure_start = None
    elif action == 'measure': draw_mode = 'measure'; measure_start = None
    elif action == 'black': draw_color = 0
    elif action == 'white': draw_color = 255
    elif action == 'mm':
        request_mm_input = True
    elif action == 'save':
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        save_name = f"map_{timestamp}.pgm"
        cv2.imwrite(save_name, img)
        print(f"Saved as {save_name}!")
    elif action == 'exit':
        running = False

window_name = 'Wildbot Map Editor Pro'
cv2.namedWindow(window_name)
cv2.setMouseCallback(window_name, draw_callback)

while running:
    # 建立畫布
    h, w = img.shape
    canvas_h = h * scale_factor
    canvas = np.zeros((canvas_h, w * scale_factor + sidebar_width, 3), dtype=np.uint8)
    
    # 渲染地圖
    map_color = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    map_upscale = cv2.resize(map_color, (w * scale_factor, h * scale_factor), interpolation=cv2.INTER_NEAREST)
    canvas[0:h*scale_factor, 0:w*scale_factor] = map_upscale
    
    # 渲染預覽
    color = (0, 0, 255) # 預覽用紅色
    length = target_len_px if target_len_px else 50.0
    
    if draw_mode == 'line':
        # 直線預覽 (先縮放再取整，避免縮短)
        r = rotation_angle * np.pi / 180
        half_len = length / 2
        fx1, fy1 = cx - half_len * np.cos(r), cy - half_len * np.sin(r)
        fx2, fy2 = cx + half_len * np.cos(r), cy + half_len * np.sin(r)
        
        x1, y1 = int(np.round(fx1 * scale_factor)), int(np.round(fy1 * scale_factor))
        x2, y2 = int(np.round(fx2 * scale_factor)), int(np.round(fy2 * scale_factor))
        
        cv2.line(canvas, (x1, y1), (x2, y2), color, line_thickness * scale_factor)
        current_dist_mm = length * resolution
    
    elif draw_mode == 'square':
        # 正方形預覽 (先縮放再取整，避免旋轉時變形)
        corners = get_rotated_square((cx, cy), length, rotation_angle)
        display_corners = np.round(corners * scale_factor).astype(np.int32)
        cv2.polylines(canvas, [display_corners], True, color, 2)
        current_dist_mm = length * resolution
    
    elif draw_mode == 'measure':
        if measure_start:
            cv2.line(canvas, (measure_start[0]*scale_factor, measure_start[1]*scale_factor), (cx*scale_factor, cy*scale_factor), (0, 255, 0), 2)
            d_px = np.sqrt((cx-measure_start[0])**2 + (cy-measure_start[1])**2)
            current_dist_mm = d_px * resolution
        else:
            current_dist_mm = 0
    else:
        current_dist_mm = 0

    # 渲染 Sidebar
    draw_sidebar(canvas)
    
    cv2.imshow(window_name, canvas)
    key = cv2.waitKey(1) & 0xFF
    if key == ord('q'): running = False
    elif key == ord('1'): handle_action('line')
    elif key == ord('2'): handle_action('square')
    elif key == ord('3'): handle_action('black')
    elif key == ord('4'): handle_action('white')
    elif key == ord('m'): handle_action('mm')
    elif key == ord('t'): handle_action('measure')
    elif key == ord('s'): handle_action('save')
    elif key == ord('r'): handle_action('square' if draw_mode == 'line' else 'line')
    elif key == 26: # Ctrl+Z
        if history:
            img = history.pop()
            print("Undo!")

    # 在主迴圈中安全地處理 Tkinter 輸入
    if request_mm_input:
        val = get_mm_input()
        if val is not None:
            target_len_px = val / resolution
            print(f"設定長度：{val} mm")
        request_mm_input = False

cv2.destroyAllWindows()
root.destroy()
