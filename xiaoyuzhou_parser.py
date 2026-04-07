# xiaoyuzhou_parser.py - 小宇宙播客链接解析器
import requests
import re
import json

class XiaoyuzhouParser:
    """解析小宇宙播客链接，提取音频URL和播客信息"""
    
    HEADERS = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        'Accept-Encoding': 'gzip, deflate, br',
        'Connection': 'keep-alive',
        'Upgrade-Insecure-Requests': '1',
        'Sec-Fetch-Dest': 'document',
        'Sec-Fetch-Mode': 'navigate',
        'Sec-Fetch-Site': 'none',
        'Cache-Control': 'max-age=0',
    }
    
    @staticmethod
    def parse_episode_url(url):
        """
        解析小宇宙单集链接
        返回: {
            'title': '播客标题',
            'audio_url': '音频文件URL',
            'cover': '封面图片URL',
            'description': '播客描述'
        }
        """
        try:
            # 获取网页内容
            response = requests.get(url, headers=XiaoyuzhouParser.HEADERS, timeout=15)
            response.raise_for_status()
            html = response.text
            
            print(f"获取网页成功，长度: {len(html)}")
            
            # 尝试多种方法提取音频URL
            result = None
            
            # 方法1: 从 window.__INITIAL_STATE__ 提取
            result = XiaoyuzhouParser._extract_from_initial_state(html)
            if result and result.get('audio_url'):
                print("从 INITIAL_STATE 提取成功")
                return result
            
            # 方法2: 从页面中的 JSON 数据提取
            result = XiaoyuzhouParser._extract_audio_from_json(html)
            if result and result.get('audio_url'):
                print("从 JSON 提取成功")
                return result
            
            # 方法3: 从 meta 标签提取
            result = XiaoyuzhouParser._extract_audio_from_meta(html)
            if result and result.get('audio_url'):
                print("从 meta 提取成功")
                return result
            
            # 方法4: 从 script 标签提取
            result = XiaoyuzhouParser._extract_audio_from_script(html)
            if result and result.get('audio_url'):
                print("从 script 提取成功")
                return result
            
            print("所有方法都未能提取到音频URL")
            return None
            
        except Exception as e:
            print(f'解析小宇宙链接出错: {e}')
            import traceback
            traceback.print_exc()
            return None
    
    @staticmethod
    def _extract_from_initial_state(html):
        """从 window.__INITIAL_STATE__ 提取数据"""
        try:
            # 查找 window.__INITIAL_STATE__ = {...}
            pattern = r'window\.__INITIAL_STATE__\s*=\s*({.+?});\s*</script>'
            matches = re.findall(pattern, html, re.DOTALL)
            
            if not matches:
                # 尝试其他格式
                pattern = r'window\.__INITIAL_STATE__\s*=\s*({.+?});'
                matches = re.findall(pattern, html, re.DOTALL)
            
            if matches:
                json_str = matches[0]
                # 清理可能的转义字符
                json_str = json_str.replace('\\"', '"')
                data = json.loads(json_str)
                
                return XiaoyuzhouParser._parse_state_data(data)
            
            return None
        except Exception as e:
            print(f'从 INITIAL_STATE 提取出错: {e}')
            return None
    
    @staticmethod
    def _parse_state_data(data):
        """解析 state 数据结构"""
        try:
            result = {}
            
            # 尝试找到 episode 数据
            episode = None
            
            # 常见的数据结构路径
            if 'episode' in data:
                episode = data['episode']
            elif 'episodeDetail' in data:
                episode = data['episodeDetail']
            elif 'entities' in data and 'episodes' in data['entities']:
                episodes = data['entities']['episodes']
                if episodes:
                    episode = list(episodes.values())[0]
            elif 'data' in data and 'episode' in data['data']:
                episode = data['data']['episode']
            
            if episode:
                # 提取音频URL
                if 'audio' in episode:
                    result['audio_url'] = episode['audio']
                elif 'mediaUrl' in episode:
                    result['audio_url'] = episode['mediaUrl']
                elif 'audioUrl' in episode:
                    result['audio_url'] = episode['audioUrl']
                
                # 提取标题
                if 'title' in episode:
                    result['title'] = episode['title']
                
                # 提取描述
                if 'description' in episode:
                    result['description'] = episode['description']
                elif 'showNotes' in episode:
                    result['description'] = episode['showNotes']
                
                # 提取封面
                if 'cover' in episode:
                    result['cover'] = episode['cover']
                elif 'image' in episode:
                    result['cover'] = episode['image']
                
                # 提取播客名称
                if 'podcast' in episode and isinstance(episode['podcast'], dict):
                    if 'title' in episode['podcast']:
                        result['podcast_name'] = episode['podcast']['title']
                
            return result if result.get('audio_url') else None
            
        except Exception as e:
            print(f'解析 state 数据出错: {e}')
            return None
    
    @staticmethod
    def _extract_audio_from_json(html):
        """从页面中的 JSON 数据提取音频URL"""
        try:
            # 查找包含 audio 的 JSON
            patterns = [
                r'"audio"\s*:\s*"(https?://[^"]+\.(?:mp3|m4a|mp4)[^"]*)"',
                r'"mediaUrl"\s*:\s*"(https?://[^"]+\.(?:mp3|m4a|mp4)[^"]*)"',
                r'"audioUrl"\s*:\s*"(https?://[^"]+\.(?:mp3|m4a|mp4)[^"]*)"',
                r'"url"\s*:\s*"(https?://[^"]*audio[^"]*\.(?:mp3|m4a)[^"]*)"',
            ]
            
            for pattern in patterns:
                matches = re.findall(pattern, html)
                if matches:
                    audio_url = matches[0].replace('\\/', '/')
                    return {'audio_url': audio_url}
            
            return None
        except Exception as e:
            print(f'从JSON提取音频出错: {e}')
            return None
    
    @staticmethod
    def _extract_audio_from_meta(html):
        """从 meta 标签提取音频URL"""
        try:
            # 查找 Open Graph 音频标签
            patterns = [
                r'<meta[^>]+property="og:audio"[^>]+content="(https?://[^"]+)"',
                r'<meta[^>]+property="og:audio:secure_url"[^>]+content="(https?://[^"]+)"',
            ]
            
            for pattern in patterns:
                matches = re.findall(pattern, html)
                if matches:
                    return {'audio_url': matches[0]}
            
            return None
        except Exception as e:
            print(f'从meta提取音频出错: {e}')
            return None
    
    @staticmethod
    def _extract_audio_from_script(html):
        """从 script 标签提取音频URL"""
        try:
            # 查找包含音频URL的 script
            patterns = [
                r'<script[^>]*>.*?"(https?://[^"]*audio[^"]*\.(?:mp3|m4a)[^"]*)".*?</script>',
                r'<script[^>]*>.*?"(https?://[^"]*xiaoyuzhou[^"]*\.(?:mp3|m4a)[^"]*)".*?</script>',
            ]
            
            for pattern in patterns:
                matches = re.findall(pattern, html, re.DOTALL)
                if matches:
                    return {'audio_url': matches[0]}
            
            return None
        except Exception as e:
            print(f'从script提取音频出错: {e}')
            return None


# 测试函数
if __name__ == '__main__':
    # 测试链接
    test_url = 'https://www.xiaoyuzhoufm.com/episode/69b95402caaea1fb3bc503df'
    
    print(f"正在解析链接: {test_url}")
    print("-" * 50)
    
    parser = XiaoyuzhouParser()
    result = parser.parse_episode_url(test_url)
    
    if result:
        print('\n解析成功！')
        print(f"标题: {result.get('title', 'N/A')}")
        print(f"音频URL: {result.get('audio_url', 'N/A')}")
        print(f"封面: {result.get('cover', 'N/A')}")
        print(f"播客名称: {result.get('podcast_name', 'N/A')}")
    else:
        print('\n解析失败，无法获取音频URL')
