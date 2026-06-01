import network
from machine import Pin, PWM
import dht
import time
import usocket as socket
import json
from neopixel import NeoPixel

# 핀 설정
NEOPIXEL_PIN = 14
DHT11_PIN = 4
BUZZER_PIN = 5

# 하드웨어 초기화
np = NeoPixel(Pin(NEOPIXEL_PIN, Pin.OUT), 12) # 네오픽셀 12개 기준
sensor = dht.DHT11(Pin(DHT11_PIN))
buzzer = PWM(Pin(BUZZER_PIN))
buzzer.deinit() # 처음에는 부저 끄기

# 글로벌 상태 변수
buzzer_enabled = True  # 웹에서 경고음 ON/OFF 제어용 변수
last_buzzer_time = 0   # 부저 1초 간격을 위한 타이머 변수
buzzer_state = False   # 부저 토글 상태

# Wi-Fi 네트워크 설정 (사용자 환경에 맞게 수정)
SSID = 'Mook'
PASSWORD = '13791379'

def connect_wifi(SSID, PASSWORD):
    wifi = network.WLAN(network.STA_IF)
    wifi.active(True)
    if not wifi.isconnected():
        wifi.connect(SSID, PASSWORD)
        while not wifi.isconnected():
            pass
    print('Connected to', SSID)
    print('ESP32 IP Address:', wifi.ifconfig()[0])

# 네오픽셀 색상 변경 함수
def set_neopixel_color(r, g, b):
    for i in range(12):
        np[i] = (r, g, b)
    np.write()

# 센서 데이터 측정 및 상태 판단 함수
def get_sensor_data():
    global buzzer_enabled, last_buzzer_time, buzzer_state
    
    try:
        sensor.measure()
        temp = sensor.temperature()
        humi = sensor.humidity()
    except Exception as e:
        # 센서 읽기 실패 시 기본값 처리
        temp, humi = 0, 0

    # 3. 온도 30도 이상 -> 빨간색
    if temp >= 30:
        set_neopixel_color(255, 0, 0)
    # 5. 온도와 습도 모두 정상 범위 -> 초록색
    elif temp < 30 and humi < 70:
        set_neopixel_color(0, 255, 0)
    
    # 4. 습도 70% 이상이면서 경고음이 ON 상태일 때 부저 울림 (비동기 1초 간격)
    current_time = time.time()
    if humi >= 70 and buzzer_enabled:
        if current_time - last_buzzer_time >= 1:
            buzzer_state = not buzzer_state
            if buzzer_state:
                buzzer.init(freq=1000, duty=512) # 1kHz 소리 켜기
            else:
                buzzer.deinit() # 소리 끄기
            last_buzzer_time = current_time
    else:
        buzzer.deinit() # 습도가 정상종료되거나 경고음 OFF면 부저 끄기

    # 6. 온도 또는 습도가 위험 범위인지 판단
    danger = "Y" if (temp >= 30 or humi >= 70) else "N"

    data = {
        'temperature': temp,
        'humidity': humi,
        'danger': danger,
        'buzzer': "ON" if buzzer_enabled else "OFF"
    }
    return json.dumps(data)

# 메인 웹 페이지 HTML (AJAX 실시간 갱신 포함)
def get_main_page():
    html = """<!DOCTYPE html>
<html>
<head>
    <meta charset="UTF-8">
    <title>스마트홈 환기 시스템</title>
    <style>
        body { font-family: Arial, sans-serif; text-align: center; margin-top: 50px; background-color: #f4f4f9; }
        .container { display: inline-block; padding: 20px; background: white; border-radius: 10px; box-shadow: 0 0 10px rgba(0,0,0,0.1); }
        .btn { padding: 10px 20px; margin: 5px; font-size: 16px; cursor: pointer; border: none; border-radius: 5px; }
        .btn-on { background-color: #4CAF50; color: white; }
        .btn-off { background-color: #f44336; color: white; }
        .btn-refresh { background-color: #008CBA; color: white; }
        #warning { color: red; font-weight: bold; font-size: 24px; margin: 20px 0; display: none; }
    </style>
    <script>
        function loadData() {
            fetch("/data").then(response => response.json()).then(data => {
                document.getElementById('temperature').textContent = data.temperature;
                document.getElementById('humidity').textContent = data.humidity;
                document.getElementById('buzzer_status').textContent = data.buzzer;
                
                // 6. 위험 범위 진입 시 문구 표시 토글
                if(data.danger === "Y") {
                    document.getElementById('warning').style.display = 'block';
                } else {
                    document.getElementById('warning').style.display = 'none';
                }
            });
        }
        
        function controlBuzzer(state) {
            fetch("/buzzer?state=" + state).then(() => loadData());
        }

        // 5초마다 자동으로 새로고침 시행
        setInterval(loadData, 5000);
        window.onload = loadData;
    </script>
</head>
<body>
    <div class="container">
        <h1>스마트홈 제어 센터</h1>
        <hr>
        <h2>현재 온도: <span id="temperature">-</span>°C</h2>
        <h2>현재 습도: <span id="humidity">-</span>%</h2>
        <h3>경고음 설정 상태: <span id="buzzer_status">-</span></h3>
        
        <div id="warning">⚠️ 환기가 필요합니다! ⚠️</div>
        
        <<hr>
        <button class="btn btn-on" onclick="controlBuzzer('on')">경고음 ON</button>
        <button class="btn btn-off" onclick="controlBuzzer('off')">경고음 OFF</button>
        <button class="btn btn-refresh" onclick="loadData()">센서값 새로고침</button>
    </div>
</body>
</html>"""
    return html

def web_server():
    global buzzer_enabled
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    s.bind(('', 80))
    s.listen(5)
    
    # 넌블로킹(Non-blocking) 설정으로 소켓 대기 중에도 부저 타이머가 돌아가도록 처리
    s.settimeout(0.5) 
    
    while True:
        try:
            # 부저와 센서 상태를 주기적으로 업데이트하기 위해 루프 내에서 상시 실행
            get_sensor_data()
            
            try:
                conn, addr = s.accept()
            except OSError:
                continue # 접속 요청이 없으면 루프 처음으로 돌아가 센서/부저 상태 다시 체크
                
            request = conn.recv(1024).decode()
            
            # API 처리: 실시간 데이터 요청
            if '/data' in request:
                response = get_sensor_data()
                conn.send('HTTP/1.1 200 OK\n')
                conn.send('Content-Type: application/json\n')
                conn.send('Connection: close\n\n')
                conn.sendall(response)
                
            # API 처리: 부저 버튼 제어 요청
            elif '/buzzer?state=on' in request:
                buzzer_enabled = True
                conn.send('HTTP/1.1 200 OK\nConnection: close\n\n')
            elif '/buzzer?state=off' in request:
                buzzer_enabled = False
                buzzer.deinit()
                conn.send('HTTP/1.1 200 OK\nConnection: close\n\n')
                
            # 메인 HTML 페이지 요청
            else:
                conn.send('HTTP/1.1 200 OK\n')
                conn.send('Content-Type: text/html; charset=UTF-8\n')
                conn.send('Connection: close\n\n')
                conn.sendall(get_main_page())
                
            conn.close()
        except Exception as e:
            pass

# 시스템 시작
connect_wifi(SSID, PASSWORD)
web_server()