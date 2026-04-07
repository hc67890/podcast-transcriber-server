# server_segmented.py - 分段播客转写后端服务（支持任意时长音频）
from flask import Flask, request, jsonify
from flask_cors import CORS
import json
import time
import os
import sys
import requests
import warnings
import re
import threading
import uuid
import subprocess
from datetime import datetime
from xiaoyuzhou_parser import XiaoyuzhouParser

warnings.filterwarnings('ignore')

app = Flask(__name__)
CORS(app)

# 目录设置
TEMP_DIR = os.path.join(os.path.dirname(__file__), 'temp')
os.makedirs(TEMP_DIR, exist_ok=True)

LOG_FILE = os.path.join(os.path.dirname(__file__), 'segmented_server.log')

# 分段配置 - 适配Render免费版15分钟限制
# 使用更小的分段确保在限制内完成
SEGMENT_DURATION = int(os.environ.get('SEGMENT_DURATION', 120))  # 默认2分钟（120秒）
MAX_SEGMENT_DURATION = 180  # 最大3分钟

# 任务存储（内存中，生产环境应该用数据库）
tasks = {}
tasks_lock = threading.Lock()

def log(msg):
    timestamp = time.strftime('%H:%M:%S')
    log_msg = f"[{timestamp}] {msg}"
    print(log_msg)
    with open(LOG_FILE, 'a', encoding='utf-8') as f:
        f.write(log_msg + '\n')

def get_audio_duration(audio_file):
    """获取音频时长（秒）"""
    try:
        cmd = [
            'ffprobe', '-v', 'error', '-show_entries', 'format=duration',
            '-of', 'default=noprint_wrappers=1:nokey=1', audio_file
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        duration = float(result.stdout.strip())
        return duration
    except Exception as e:
        log(f"获取音频时长失败: {e}")
        return None

def split_audio(audio_file, task_id, segment_duration=SEGMENT_DURATION):
    """将音频分割成多个片段"""
    try:
        log(f"[{task_id}] 开始分割音频...")
        
        # 获取音频时长
        duration = get_audio_duration(audio_file)
        if not duration:
            log(f"[{task_id}] 无法获取音频时长")
            return None
        
        log(f"[{task_id}] 音频总时长: {duration:.2f}秒 ({duration/60:.2f}分钟)")
        
        # 计算分段数
        num_segments = int(duration / segment_duration) + 1
        log(f"[{task_id}] 将分割为 {num_segments} 个片段")
        
        segments = []
        base_name = os.path.splitext(os.path.basename(audio_file))[0]
        
        for i in range(num_segments):
            start_time = i * segment_duration
            end_time = min((i + 1) * segment_duration, duration)
            actual_duration = end_time - start_time
            
            # 跳过太短的片段（少于5秒）
            if actual_duration < 5:
                continue
            
            segment_file = os.path.join(TEMP_DIR, f'{base_name}_segment_{i:03d}.m4a')
            
            # 使用ffmpeg切割音频
            cmd = [
                'ffmpeg', '-y', '-i', audio_file,
                '-ss', str(start_time),
                '-t', str(actual_duration),
                '-c:a', 'copy',
                '-loglevel', 'error',
                segment_file
            ]
            
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
            
            if os.path.exists(segment_file) and os.path.getsize(segment_file) > 0:
                segments.append({
                    'index': i,
                    'file': segment_file,
                    'start_time': start_time,
                    'duration': actual_duration
                })
                log(f"[{task_id}] 片段 {i+1}/{num_segments} 创建成功")
            else:
                log(f"[{task_id}] 片段 {i+1}/{num_segments} 创建失败")
        
        log(f"[{task_id}] 音频分割完成，共 {len(segments)} 个有效片段")
        return segments
        
    except Exception as e:
        log(f"[{task_id}] 分割音频出错: {e}")
        import traceback
        log(traceback.format_exc())
        return None

def transcribe_segment(segment_file, segment_index, task_id):
    """转写单个音频片段"""
    try:
        log(f"[{task_id}] 开始转写片段 {segment_index+1}...")
        import whisper
        
        # 使用 tiny 模型（快速）
        model = whisper.load_model("tiny")
        
        result = model.transcribe(
            segment_file,
            language="zh",
            task="transcribe",
            initial_prompt="这是一段中文播客内容，请准确识别。",
            verbose=False
        )
        
        text = result["text"].strip()
        log(f"[{task_id}] 片段 {segment_index+1} 转写完成，长度: {len(text)} 字符")
        
        return text
        
    except Exception as e:
        log(f"[{task_id}] 片段 {segment_index+1} 转写出错: {e}")
        return ""

def transcribe_audio_segmented(segments, task_id):
    """分段转写音频"""
    try:
        import whisper
        
        # 加载模型（只加载一次）
        log(f"[{task_id}] 加载Whisper模型...")
        model = whisper.load_model("tiny")
        
        all_texts = []
        total_segments = len(segments)
        
        for i, segment in enumerate(segments):
            # 更新进度
            progress = 30 + int((i / total_segments) * 60)  # 30-90% 是转写阶段
            with tasks_lock:
                if task_id in tasks:
                    tasks[task_id]['progress'] = progress
                    tasks[task_id]['current_segment'] = i + 1
                    tasks[task_id]['total_segments'] = total_segments
            
            log(f"[{task_id}] 转写片段 {i+1}/{total_segments}...")
            
            try:
                result = model.transcribe(
                    segment['file'],
                    language="zh",
                    task="transcribe",
                    initial_prompt="这是一段中文播客内容，请准确识别。",
                    verbose=False
                )
                
                text = result["text"].strip()
                if text:
                    all_texts.append(text)
                    log(f"[{task_id}] 片段 {i+1} 转写完成，{len(text)} 字符")
                
                # 删除已转写的临时片段文件
                try:
                    os.remove(segment['file'])
                except:
                    pass
                    
            except Exception as e:
                log(f"[{task_id}] 片段 {i+1} 转写出错: {e}")
                continue
        
        # 合并所有文本
        full_text = ' '.join(all_texts)
        log(f"[{task_id}] 所有片段转写完成，总长度: {len(full_text)} 字符")
        
        return full_text
        
    except Exception as e:
        log(f"[{task_id}] 分段转写出错: {e}")
        import traceback
        log(traceback.format_exc())
        return None

def format_transcript(text):
    """格式化转写文本"""
    # 基础清理
    text = text.strip()
    text = re.sub(r'\s+', '', text)
    
    # 智能添加标点
    text = add_punctuation(text)
    
    # 格式化为短行
    lines = format_to_short_lines(text)
    
    # 合并为段落
    result = '\n\n'.join(lines)
    return result

def add_punctuation(text):
    """智能添加标点符号"""
    # 语气词后面加逗号
    modal_words = ['呢', '啊', '哦', '嗯', '哎', '唉', '哈', '呀', '哇', '吧', '吗', '嘛']
    for word in modal_words:
        text = re.sub(f'{word}(?![，。！？])', f'{word}，', text)
    
    # 连接词后面加逗号
    conn_words = ['但是', '不过', '然后', '接着', '所以', '因此', '因为', '而且', '并且', '或者', '还是']
    for word in conn_words:
        text = text.replace(f'{word}', f'{word}，')
    
    # 句末加句号（如果没有标点）
    text = re.sub(r'([^，。！？\n])\n', r'\1。\n', text)
    if not text.endswith(('。', '！', '？', '，')):
        text += '。'
    
    return text

def format_to_short_lines(text):
    """格式化为短行（每行15-25字）"""
    lines = []
    paragraphs = text.split('\n')
    
    for paragraph in paragraphs:
        if not paragraph.strip():
            continue
        
        current_line = ""
        for char in paragraph:
            current_line += char
            
            # 检查是否需要断行
            if len(current_line) >= 20:
                # 在标点处断行
                if char in '，。！？；：':
                    lines.append(current_line)
                    current_line = ""
                elif len(current_line) >= 25:
                    lines.append(current_line)
                    current_line = ""
        
        if current_line:
            lines.append(current_line)
    
    # 合并为段落（每段3-6行）
    paragraphs = []
    current_para = []
    for i, line in enumerate(lines):
        current_para.append(line)
        if len(current_para) >= 4 or i == len(lines) - 1:
            paragraphs.append('\n'.join(current_para))
            current_para = []
    
    return paragraphs

def download_audio(audio_url, task_id):
    """下载音频文件"""
    try:
        log(f"[{task_id}] 下载音频文件...")
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Referer': 'https://www.xiaoyuzhoufm.com/'
        }
        response = requests.get(audio_url, headers=headers, timeout=120, stream=True)
        
        if response.status_code == 200:
            temp_file = os.path.join(TEMP_DIR, f'audio_{task_id}.m4a')
            total_size = 0
            with open(temp_file, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
                        total_size += len(chunk)
            log(f"[{task_id}] 音频下载完成: {total_size/1024/1024:.2f} MB")
            return temp_file
        else:
            log(f"[{task_id}] 下载失败: {response.status_code}")
            return None
    except Exception as e:
        log(f"[{task_id}] 下载出错: {e}")
        return None

def process_task(task_id, podcast_url):
    """后台处理任务（分段转写版本）"""
    log(f"[{task_id}] 开始后台处理任务（分段转写模式）")
    
    try:
        # 更新状态：解析中
        with tasks_lock:
            tasks[task_id]['status'] = 'parsing'
            tasks[task_id]['progress'] = 10
        
        # 解析播客链接
        episode_info = XiaoyuzhouParser.parse_episode_url(podcast_url)
        if not episode_info or not episode_info.get('audio_url'):
            with tasks_lock:
                tasks[task_id]['status'] = 'failed'
                tasks[task_id]['error'] = '无法获取播客音频'
            return
        
        audio_url = episode_info['audio_url']
        title = episode_info.get('title', '播客转写结果')
        duration = episode_info.get('duration', 0)
        
        with tasks_lock:
            tasks[task_id]['title'] = title
            tasks[task_id]['podcast_duration'] = duration
            tasks[task_id]['status'] = 'downloading'
            tasks[task_id]['progress'] = 20
        
        # 下载音频
        audio_file = download_audio(audio_url, task_id)
        if not audio_file:
            with tasks_lock:
                tasks[task_id]['status'] = 'failed'
                tasks[task_id]['error'] = '下载音频失败'
            return
        
        # 更新状态：分割音频
        with tasks_lock:
            tasks[task_id]['status'] = 'segmenting'
            tasks[task_id]['progress'] = 25
        
        # 分割音频
        segments = split_audio(audio_file, task_id)
        
        # 删除原始音频文件
        try:
            os.remove(audio_file)
        except:
            pass
        
        if not segments:
            with tasks_lock:
                tasks[task_id]['status'] = 'failed'
                tasks[task_id]['error'] = '音频分割失败'
            return
        
        with tasks_lock:
            tasks[task_id]['total_segments'] = len(segments)
            tasks[task_id]['status'] = 'transcribing'
            tasks[task_id]['progress'] = 30
        
        # 分段转写
        transcription = transcribe_audio_segmented(segments, task_id)
        
        if transcription:
            # 格式化文本
            formatted_text = format_transcript(transcription)
            
            with tasks_lock:
                tasks[task_id]['status'] = 'completed'
                tasks[task_id]['progress'] = 100
                tasks[task_id]['content'] = formatted_text
                tasks[task_id]['completed_at'] = datetime.now().isoformat()
            log(f"[{task_id}] 任务完成")
        else:
            with tasks_lock:
                tasks[task_id]['status'] = 'failed'
                tasks[task_id]['error'] = '转写失败'
            log(f"[{task_id}] 任务失败")
            
    except Exception as e:
        log(f"[{task_id}] 任务出错: {e}")
        import traceback
        log(traceback.format_exc())
        with tasks_lock:
            tasks[task_id]['status'] = 'failed'
            tasks[task_id]['error'] = str(e)

@app.route('/api/transcribe', methods=['POST'])
def transcribe():
    """提交转写任务"""
    try:
        data = request.get_json()
        podcast_url = data.get('url')
        
        if not podcast_url:
            return jsonify({'success': False, 'message': '请提供播客链接'})
        
        # 生成任务ID
        task_id = str(uuid.uuid4())[:8]
        
        # 创建任务
        with tasks_lock:
            tasks[task_id] = {
                'id': task_id,
                'url': podcast_url,
                'status': 'pending',
                'progress': 0,
                'title': '',
                'content': '',
                'error': '',
                'podcast_duration': 0,
                'current_segment': 0,
                'total_segments': 0,
                'created_at': datetime.now().isoformat(),
                'completed_at': None
            }
        
        log(f"[{task_id}] 创建分段转写任务: {podcast_url}")
        
        # 启动后台线程处理
        thread = threading.Thread(target=process_task, args=(task_id, podcast_url))
        thread.daemon = True
        thread.start()
        
        return jsonify({
            'success': True,
            'data': {
                'task_id': task_id,
                'message': '分段转写任务已提交，支持任意时长音频',
                'mode': 'segmented'
            }
        })
        
    except Exception as e:
        log(f"创建任务出错: {e}")
        return jsonify({'success': False, 'message': f'创建任务失败: {str(e)}'})

@app.route('/api/task/<task_id>', methods=['GET'])
def get_task_status(task_id):
    """查询任务状态"""
    with tasks_lock:
        task = tasks.get(task_id)
    
    if not task:
        return jsonify({'success': False, 'message': '任务不存在'})
    
    return jsonify({
        'success': True,
        'data': task
    })

@app.route('/api/test', methods=['GET'])
def test():
    """测试接口"""
    return jsonify({
        'message': '分段播客转写服务运行正常',
        'status': 'ok',
        'mode': '分段转写（支持任意时长）',
        'segment_duration': f'{SEGMENT_DURATION}秒/段'
    })

if __name__ == '__main__':
    # 清空日志
    with open(LOG_FILE, 'w', encoding='utf-8') as f:
        f.write('')
    
    log('分段播客转写服务启动...')
    log(f'配置: 每段 {SEGMENT_DURATION} 秒')
    log('支持任意时长音频转写')
    log('访问 http://localhost:5000/api/test 测试服务')
    
    app.run(host='0.0.0.0', port=5000, debug=False, threaded=True)
