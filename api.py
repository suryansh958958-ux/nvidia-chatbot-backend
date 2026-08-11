from flask import Flask, request, jsonify, send_file
from flask_cors import CORS
import requests
import json
import base64
import os
import uuid
from werkzeug.utils import secure_filename
import tempfile
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Allow Arena to connect

# ============================================================
# CONFIGURATION
# ============================================================
UPLOAD_FOLDER = tempfile.gettempdir()
ALLOWED_EXTENSIONS = {
    'png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp',  # Images
    'mp4', 'mov', 'avi', 'mkv', 'wmv', 'flv',  # Videos
    'mp3', 'wav', 'aac', 'flac',  # Audio
    'pdf', 'docx', 'txt', 'md'  # Documents
}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB

app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = MAX_FILE_SIZE

# ============================================================
# YOUR 6 FIXED API KEYS (Embedded - No user input needed)
# ============================================================
NVIDIA_API_KEYS = {
    'nemotron-embed': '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',
    'glm-5.2': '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',
    'nemotron-ultra': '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',
    'deepseek-flash': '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',
    'deepseek-pro': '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',
    'gemma': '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'
}

MODEL_NAMES = {
    'nemotron-embed': 'nvidia/nemotron-3-embed-1b',
    'glm-5.2': 'z-ai/glm-5.2',
    'nemotron-ultra': 'nvidia/nemotron-3-ultra-550b-a55b',
    'deepseek-flash': 'deepseek-ai/deepseek-v4-flash',
    'deepseek-pro': 'deepseek-ai/deepseek-v4-pro',
    'gemma': 'google/gemma-4-31b-it'
}

MODEL_DESCRIPTIONS = {
    'nemotron-embed': '⚡ Fast embeddings & retrieval - Good for search and RAG',
    'glm-5.2': '🧠 Versatile reasoning & coding - Great for complex problems',
    'nemotron-ultra': '💭 Deep reasoning with thinking mode - Shows thought process',
    'deepseek-flash': '⚡ Fast, efficient reasoning - Quick responses',
    'deepseek-pro': '🎯 High-performance general chat - Best all-rounder',
    'gemma': '📚 Advanced instruction-following - Great for detailed tasks'
}


# ============================================================
# HELPER FUNCTIONS
# ============================================================
def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def get_file_type(filename):
    ext = filename.rsplit('.', 1)[1].lower() if '.' in filename else ''
    image_exts = {'png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp'}
    video_exts = {'mp4', 'mov', 'avi', 'mkv', 'wmv', 'flv'}
    audio_exts = {'mp3', 'wav', 'aac', 'flac'}

    if ext in image_exts:
        return 'image'
    elif ext in video_exts:
        return 'video'
    elif ext in audio_exts:
        return 'audio'
    else:
        return 'document'


def encode_file_to_base64(file_path):
    with open(file_path, 'rb') as f:
        return base64.b64encode(f.read()).decode('utf-8')


# ============================================================
# HEALTH CHECK
# ============================================================
@app.route('/', methods=['GET'])
def home():
    return jsonify({
        'status': '✅ NVIDIA AI Chatbot Backend is running!',
        'version': '2.0',
        'models_available': list(NVIDIA_API_KEYS.keys()),
        'models': MODEL_DESCRIPTIONS,
        'file_support': {
            'max_size': '50MB',
            'supported_types': list(ALLOWED_EXTENSIONS)
        },
        'endpoints': {
            '/': 'GET - Health check',
            '/api/models': 'GET - List all models',
            '/api/chat': 'POST - Send messages (text only)',
            '/api/chat/multimodal': 'POST - Send messages with files (images/videos)',
            '/api/upload': 'POST - Upload file only'
        }
    })


# ============================================================
# LIST MODELS
# ============================================================
@app.route('/api/models', methods=['GET'])
def get_models():
    models = []
    for key in NVIDIA_API_KEYS.keys():
        models.append({
            'id': key,
            'name': key.replace('-', ' ').title(),
            'description': MODEL_DESCRIPTIONS.get(key, 'AI Model'),
            'supports_files': key in ['nemotron-ultra', 'deepseek-flash', 'gemma']
        })
    return jsonify(models)


# ============================================================
# TEXT-ONLY CHAT ENDPOINT - MAIN ENDPOINT ARENA CALLS
# ============================================================
@app.route('/api/chat', methods=['POST'])
def chat():
    try:
        data = request.json
        model_id = data.get('modelId')  # Arena sends 'modelId'
        messages = data.get('messages')  # Arena sends messages array

        if not model_id or not messages:
            return jsonify({'error': 'Missing modelId or messages'}), 400

        return process_chat_request(model_id, messages)

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return jsonify({'error': str(e)}), 500


# ============================================================
# MULTIMODAL CHAT ENDPOINT (With File Upload)
# ============================================================
@app.route('/api/chat/multimodal', methods=['POST'])
def chat_multimodal():
    try:
        model_id = request.form.get('modelId')
        message = request.form.get('message', '')
        files = request.files.getlist('files')

        if not model_id:
            return jsonify({'error': 'Missing modelId'}), 400

        messages = []

        if files:
            for file in files:
                if file and allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
                    file.save(file_path)

                    file_type = get_file_type(filename)
                    file_base64 = encode_file_to_base64(file_path)

                    if file_type in ['image', 'video']:
                        messages.append({
                            'role': 'user',
                            'content': [
                                {
                                    'type': 'image_url',
                                    'image_url': {
                                        'url': f'data:{file.content_type};base64,{file_base64}'
                                    }
                                },
                                {
                                    'type': 'text',
                                    'text': message if message else f'Analyze this {file_type}'
                                }
                            ]
                        })
                    else:
                        messages.append({
                            'role': 'user',
                            'content': f'{message if message else "Analyze this file"}\n\nFile: {filename}\nContent: (binary data not shown)'
                        })

                    os.remove(file_path)
        else:
            messages.append({
                'role': 'user',
                'content': message
            })

        return process_chat_request(model_id, messages)

    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return jsonify({'error': str(e)}), 500


# ============================================================
# FILE UPLOAD ONLY ENDPOINT
# ============================================================
@app.route('/api/upload', methods=['POST'])
def upload_file():
    try:
        if 'file' not in request.files:
            return jsonify({'error': 'No file provided'}), 400

        file = request.files['file']
        if file.filename == '':
            return jsonify({'error': 'No file selected'}), 400

        if not allowed_file(file.filename):
            return jsonify({
                'error': f'File type not allowed. Supported: {", ".join(ALLOWED_EXTENSIONS)}'
            }), 400

        filename = secure_filename(file.filename)
        file_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
        file.save(file_path)

        file_base64 = encode_file_to_base64(file_path)
        file_type = get_file_type(filename)
        file_size = os.path.getsize(file_path)

        os.remove(file_path)

        return jsonify({
            'success': True,
            'filename': filename,
            'type': file_type,
            'size': file_size,
            'data': file_base64[:100] + '...'
        })

    except Exception as e:
        return jsonify({'error': str(e)}), 500


# ============================================================
# CORE CHAT PROCESSING FUNCTION
# ============================================================
def process_chat_request(model_id, messages):
    try:
        api_key = NVIDIA_API_KEYS.get(model_id)
        model_name = MODEL_NAMES.get(model_id)

        if not api_key:
            return jsonify({'error': f'Invalid model: {model_id}'}), 400

        print(f"📤 Sending to {model_name}...")
        print(f"📝 Messages: {json.dumps(messages, indent=2)[:200]}...")

        payload = {
            'model': model_name,
            'messages': messages,
            'temperature': 1.0,
            'top_p': 0.95,
            'max_tokens': 16384,
            'stream': False
        }

        # Special parameters for specific models
        if model_id == 'nemotron-ultra':
            payload['chat_template_kwargs'] = {'enable_thinking': True}
            payload['reasoning_budget'] = 16384
        elif model_id == 'deepseek-flash':
            payload['chat_template_kwargs'] = {
                'thinking': True,
                'reasoning_effort': 'high'
            }
        elif model_id == 'deepseek-pro':
            payload['chat_template_kwargs'] = {'thinking': False}
        elif model_id == 'gemma':
            payload['chat_template_kwargs'] = {'enable_thinking': True}

        headers = {
            'Authorization': f'Bearer {api_key}',
            'Content-Type': 'application/json'
        }

        response = requests.post(
            'https://integrate.api.nvidia.com/v1/chat/completions',
            headers=headers,
            json=payload,
            timeout=90
        )

        if response.status_code != 200:
            error_msg = f'NVIDIA API Error: {response.status_code}'
            try:
                error_data = response.json()
                error_msg += f' - {error_data.get("error", {}).get("message", response.text)}'
            except:
                error_msg += f' - {response.text}'
            return jsonify({'error': error_msg}), response.status_code

        result = response.json()
        content = result.get('choices', [{}])[0].get('message', {}).get('content', 'No response')
        reasoning = result.get('choices', [{}])[0].get('message', {}).get('reasoning', None)

        if not reasoning:
            reasoning = result.get('choices', [{}])[0].get('message', {}).get('reasoning_content', None)

        print(f"✅ Response received from {model_name}")

        return jsonify({
            'content': content,
            'reasoning': reasoning,
            'model': model_name,
            'model_id': model_id
        })

    except requests.exceptions.Timeout:
        return jsonify({'error': 'Request timeout - NVIDIA API took too long'}), 504
    except requests.exceptions.ConnectionError:
        return jsonify({'error': 'Connection error - Cannot reach NVIDIA API'}), 503
    except Exception as e:
        print(f"❌ Error: {str(e)}")
        return jsonify({'error': str(e)}), 500


# ============================================================
# RUN SERVER
# ============================================================
if __name__ == '__main__':
    print("=" * 60)
    print("🚀 NVIDIA AI Chatbot Backend (Full Version)")
    print("=" * 60)
    print("📋 Available Models:")
    for key in NVIDIA_API_KEYS.keys():
        print(f"   - {key}: {MODEL_DESCRIPTIONS.get(key, '')}")
    print("=" * 60)
    print("📁 File Support:")
    print(f"   - Images: png, jpg, jpeg, gif, bmp, webp")
    print(f"   - Videos: mp4, mov, avi, mkv, wmv, flv")
    print(f"   - Audio: mp3, wav, aac, flac")
    print(f"   - Documents: pdf, docx, txt, md")
    print(f"   - Max Size: 50MB")
    print("=" * 60)
    print("🌐 Server running on: http://localhost:5000")
    print("📡 Test: http://localhost:5000/")
    print("💬 Chat: http://localhost:5000/api/chat (POST)")
    print("📎 Multimodal: http://localhost:5000/api/chat/multimodal (POST)")
    print("=" * 60)
    print("⚠️  Press CTRL+C to stop the server")
    print("=" * 60)

    app.run(debug=True, host='0.0.0.0', port=5000)