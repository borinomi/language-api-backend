from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
import hashlib
import requests
import time

app = FastAPI(title="Language Reactor API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

def check_file_exists(data_hash):
    headers = {
        'accept': 'application/json, text/plain, */*',
        'content-type': 'application/json',
        'origin': 'https://www.languagereactor.com',
        'referer': 'https://www.languagereactor.com/',
        'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    }
    response = requests.post(
        'https://api-cdn.dioco.io/fasr_ada_UPLOAD',
        headers=headers,
        json={'dataHash': data_hash}
    )
    result = response.json()
    return result.get('data', {}).get('exists', False)

def upload_file(file_content, data_hash):
    headers = {
        'accept': '*/*',
        'content-type': 'application/octet-stream',
        'origin': 'https://www.languagereactor.com',
        'referer': 'https://www.languagereactor.com/',
        'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    }
    response = requests.post(
        f'https://api.dioco.io/fasr_uploadAudio?dataHash={data_hash}',
        headers=headers,
        data=file_content
    )
    return response.status_code == 200

def request_subtitles(data_hash, language='en'):
    headers = {
        'accept': 'application/json, text/plain, */*',
        'content-type': 'application/json',
        'origin': 'https://www.languagereactor.com',
        'referer': 'https://www.languagereactor.com/',
        'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    }
    response = requests.post(
        'https://api-cdn.dioco.io/fasr_asc',
        headers=headers,
        json={
            'source': 'UPLOAD',
            'dataHash': data_hash,
            'lang_G': language
        }
    )
    if response.status_code != 200:
        return None
    return response.json()

def wait_for_subtitles(data_hash, language='en', max_wait=300, interval=5):
    elapsed = 0
    while elapsed < max_wait:
        result = request_subtitles(data_hash, language)
        if result is None:
            return None
        status = result.get('data', {}).get('status')
        if status == 'COMPLETE':
            return result
        time.sleep(interval)
        elapsed += interval
    return None

def translate_subtitles(subs_texts, source_lang='en', dest_lang='ko'):
    f_value = (len(subs_texts) % 56) + 17
    headers = {
        'accept': 'application/json, text/plain, */*',
        'content-type': 'application/json',
        'origin': 'https://www.languagereactor.com',
        'referer': 'https://www.languagereactor.com/',
        'user-agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
    }
    json_data = {
        'AZ1_sha256': 'AAQSkZJRgABAQAAAQABAAD/2wCEAAkGBxMTEhUSEhMWFhUXF',
        'subs': subs_texts,
        'langCode_G': source_lang,
        'destLangCode_G': dest_lang,
        'f': f_value,
    }
    response = requests.post(
        'https://api-cdn.dioco.io/base_media_videoFileTranslations',
        headers=headers,
        json=json_data
    )
    if response.status_code != 200:
        return None
    return response.json()

def ms_to_srt_time(ms):
    seconds = ms / 1000
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((ms % 1000))
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def create_srt_string(subs, originals, translations):
    lines = []
    for i, (sub, orig) in enumerate(zip(subs, originals), 1):
        start = ms_to_srt_time(sub['begin'])
        end = ms_to_srt_time(sub['end'])
        lines.append(f"{i}")
        lines.append(f"{start} --> {end}")
        lines.append(orig)
        if translations and i-1 < len(translations):
            lines.append(f"({translations[i-1]})")
        lines.append("")
    return "\n".join(lines)

@app.post("/api/process")
async def process_audio(
    file: UploadFile = File(...),
    source_lang: str = Form("en"),
    transcribe_only: bool = Form(False)
):
    try:
        file_content = await file.read()

        md5_hash = hashlib.md5(file_content).hexdigest()
        file_size = len(file_content)
        data_hash = f"{md5_hash}_{file_size}"

        exists = check_file_exists(data_hash)

        if not exists:
            upload_file(file_content, data_hash)

        subtitle_result = wait_for_subtitles(data_hash, source_lang)
        if not subtitle_result:
            return JSONResponse(
                status_code=500,
                content={"error": "자막 생성 실패"}
            )

        subs = subtitle_result['data']['subs']
        subs_texts = [sub['text'] for sub in subs]

        translation_result = translate_subtitles(subs_texts, source_lang, 'ko')

        if transcribe_only:
            translations = None
        else:
            translations = translation_result['data']['subs'] if translation_result else None

        srt_content = create_srt_string(subs, subs_texts, translations)

        return {
            "status": "success",
            "srt": srt_content,
            "data_hash": data_hash
        }

    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": str(e)}
        )

@app.get("/")
def root():
    return {"message": "Language Reactor API", "version": "1.0"}