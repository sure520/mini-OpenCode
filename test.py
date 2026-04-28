from fastapi import FastAPI
from fastapi.responses import StreamingResponse, HTMLResponse
import time

app = FastAPI()

def ai_answer_stream():
    answer = "大家好，我是 AI 助手，我正在逐字输出回答内容。"
    for char in answer:
        yield char
        time.sleep(0.2)  # 模拟打字效果

@app.get("/")
def root():
    return HTMLResponse(
        content="""
        <html>
        <head><title>AI Stream Test</title></head>
        <body>
            <h1>AI Streaming Test</h1>
            <p>Visit <a href="/ai-stream">/ai-stream</a> to see the streaming response</p>
        </body>
        </html>
        """,
        status_code=200
    )

@app.get("/ai-stream")
def stream_ai():
    return StreamingResponse(
        ai_answer_stream(),
        media_type="text/plain"
    )

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=9110)