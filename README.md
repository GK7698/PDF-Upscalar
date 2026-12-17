# PDF 해상도 높이기

PDF 안의 저해상도 이미지(스캔본, 사진 등)를 고해상도로 교체합니다.
글자와 벡터 그림은 원래 확대해도 선명하므로 건드리지 않습니다.

## 설치 (Python 3.9 이상)

    pip install -r requirements.txt

## 사용

    python upscaler.py                      # 창(GUI) 실행
    python upscaler.py 문서.pdf             # 300 DPI로 변환
    python upscaler.py 문서.pdf --dpi 600 --ai -o 결과.pdf

## AI 업스케일 (선택)

1. https://github.com/xinntao/Real-ESRGAN/releases 에서 운영체제에 맞는
   `realesrgan-ncnn-vulkan` 압축 파일을 받습니다.
2. 압축 안의 실행 파일, DLL, `models` 폴더를 이 프로젝트의 `realesrgan/` 폴더에 넣습니다.
3. `--ai` 옵션 또는 창의 체크박스를 사용합니다. Vulkan을 지원하는 GPU가 필요합니다.

## 참고

- 기본 방식은 확대와 선명화이며, 없던 세부 정보가 생기지는 않습니다.
- AI 방식은 세부를 추정해 그리므로 작은 글자가 바뀔 수 있습니다. 중요한 문서는 원본과 대조하세요.
- CMYK 이미지는 RGB로 변환되어 색이 달라질 수 있습니다.
- 파일 용량이 커질 수 있습니다.
