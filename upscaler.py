#!/usr/bin/env python3
"""PDF 안의 저해상도 이미지를 고해상도로 교체합니다. 글자와 벡터는 그대로 둡니다."""
import argparse
import io
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

MAX_PIXELS = 80_000_000  # 메모리 보호용 이미지 한 장의 최대 픽셀 수


def find_ai():
    """PATH 또는 ./realesrgan 폴더에서 Real-ESRGAN 실행 파일을 찾습니다."""
    name = "realesrgan-ncnn-vulkan"
    exe = name + (".exe" if sys.platform == "win32" else "")
    app = sys.executable if getattr(sys, "frozen", False) else __file__
    local = Path(app).resolve().parent / "realesrgan" / exe
    return str(local) if local.exists() else shutil.which(name)


def ai_upscale(img, exe):
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in.png", Path(d) / "out.png"
        img.save(src)
        cmd = [exe, "-i", str(src), "-o", str(dst), "-n", "realesrgan-x4plus", "-s", "4"]
        models = Path(exe).parent / "models"
        if models.is_dir():
            cmd += ["-m", str(models)]
        subprocess.run(cmd, check=True, capture_output=True,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        with Image.open(dst) as out:
            return out.convert("RGB")


def load_image(doc, xref, smask):
    pix = pymupdf.Pixmap(doc, xref)
    if pix.colorspace is None:
        return None
    if pix.alpha:
        pix = pymupdf.Pixmap(pix, 0)
    if pix.colorspace.n not in (1, 3):
        pix = pymupdf.Pixmap(pymupdf.csRGB, pix)
    img = Image.frombytes("L" if pix.n == 1 else "RGB", (pix.width, pix.height), pix.samples)
    if smask:
        m = pymupdf.Pixmap(doc, smask)
        mask = Image.frombytes("L", (m.width, m.height), m.samples)
        img = img.convert("RGBA")
        img.putalpha(mask.resize(img.size, Image.LANCZOS))
    return img


def resize(img, size, exe):
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    base = img.convert("RGB") if alpha else img
    if exe:
        out = ai_upscale(base.convert("RGB"), exe).resize(size, Image.LANCZOS)
        if base.mode == "L":
            out = out.convert("L")
    else:
        out = base.resize(size, Image.LANCZOS)
        out = out.filter(ImageFilter.UnsharpMask(radius=1.5, percent=80, threshold=2))
    if alpha:
        out.putalpha(alpha.resize(size, Image.LANCZOS))
    return out


def page_dpis(page):
    """페이지의 이미지별 실제 DPI. 페이지당 한 번만 분석합니다."""
    result = {}
    for info in page.get_image_info(xrefs=True):
        a, b, c, d = info["transform"][:4]
        w_pt, h_pt = (a * a + b * b) ** 0.5, (c * c + d * d) ** 0.5
        xref = info["xref"]
        if xref and w_pt and h_pt:
            value = min(info["width"] * 72 / w_pt, info["height"] * 72 / h_pt)
            result[xref] = min(value, result.get(xref, value))
    return result


def upscale_pdf(src, dst, dpi=300, max_scale=4.0, use_ai=False, log=print):
    if Path(src).resolve() == Path(dst).resolve():
        raise ValueError("원본과 다른 파일 이름으로 저장하세요.")
    exe = find_ai() if use_ai else None
    if use_ai and not exe:
        raise RuntimeError("Real-ESRGAN 실행 파일이 없습니다. README를 확인하세요.")

    doc = pymupdf.open(src)
    if doc.needs_pass:
        raise ValueError("암호가 걸린 PDF는 암호를 해제한 뒤 사용하세요.")

    # 같은 이미지를 여러 페이지가 쓰면 가장 큰 배율로 한 번만 처리
    jobs = {}
    for page in doc:
        log(f"분석 중: {page.number + 1}/{doc.page_count}쪽")
        dpis = page_dpis(page)
        for info in page.get_images(full=True):
            xref, smask, w, h = info[:4]
            current = dpis.get(xref)
            if current is None:
                continue
            scale = min(dpi / current, max_scale, (MAX_PIXELS / (w * h)) ** 0.5)
            if scale > jobs.get(xref, (1.05,))[0]:
                jobs[xref] = (scale, page.number, smask, w, h)

    done = failed = 0
    for i, (xref, (scale, pno, smask, w, h)) in enumerate(jobs.items(), 1):
        try:
            log(f"[{i}/{len(jobs)}] 처리 중: {w}x{h}")
            img = load_image(doc, xref, smask)
            if img is None:
                continue
            out = resize(img, (round(w * scale), round(h * scale)), exe)
            buf = io.BytesIO()
            if out.mode != "RGBA" and doc.extract_image(xref)["ext"] == "jpeg":
                out.save(buf, "JPEG", quality=95)
            else:
                out.save(buf, "PNG")
            doc[pno].replace_image(xref, stream=buf.getvalue())
            done += 1
            log(f"[{i}/{len(jobs)}] {w}x{h} -> {out.width}x{out.height}")
        except Exception as e:
            failed += 1
            log(f"[{i}/{len(jobs)}] 건너뜀: {e}")

    log("저장 중... (용량이 크면 오래 걸립니다)")
    doc.save(dst, garbage=3, deflate=True)
    doc.close()
    log(f"완료: {done}개 향상, {failed}개 실패 -> {dst}")
    if not jobs:
        log("높일 이미지가 없습니다. (이미 충분한 해상도이거나 글자/벡터만 있는 PDF)")
    return done


def gui():
    import queue
    import threading
    import tkinter as tk
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.title("PDF 해상도 높이기")
    dpi = tk.IntVar(value=300)
    ai = tk.BooleanVar(value=False)
    status = tk.StringVar(value="PDF 파일을 선택하세요.")
    events = queue.Queue()

    def start():
        src = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
        if not src:
            return
        dst = filedialog.asksaveasfilename(
            defaultextension=".pdf", initialfile=Path(src).stem + "_upscaled.pdf")
        if not dst:
            return
        options = (dpi.get(), ai.get())
        button.config(state="disabled")
        status.set("PDF를 여는 중...")

        def work():
            try:
                upscale_pdf(src, dst, dpi=options[0], use_ai=options[1],
                            log=lambda m: events.put(("log", m)))
                events.put(("done", "저장했습니다:\n" + dst))
            except Exception as e:
                events.put(("error", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def poll():
        while not events.empty():
            kind, msg = events.get()
            status.set(msg)
            if kind != "log":
                button.config(state="normal")
                (messagebox.showinfo if kind == "done" else messagebox.showerror)("알림", msg)
        root.after(100, poll)

    tk.Label(root, text="목표 DPI").pack(pady=(12, 0))
    tk.OptionMenu(root, dpi, 150, 300, 600).pack()
    tk.Checkbutton(root, text="AI 업스케일 (Real-ESRGAN)", variable=ai).pack(pady=4)
    button = tk.Button(root, text="PDF 선택 후 변환", command=start)
    button.pack(pady=8)
    tk.Label(root, textvariable=status, wraplength=320).pack(padx=16, pady=(0, 12))
    poll()
    root.mainloop()


def main():
    if len(sys.argv) == 1:
        return gui()
    p = argparse.ArgumentParser(description="PDF 이미지 해상도 높이기")
    p.add_argument("input")
    p.add_argument("-o", "--output")
    p.add_argument("--dpi", type=int, default=300)
    p.add_argument("--max-scale", type=float, default=4.0)
    p.add_argument("--ai", action="store_true", help="Real-ESRGAN 사용")
    a = p.parse_args()
    out = a.output or str(Path(a.input).with_name(Path(a.input).stem + "_upscaled.pdf"))
    upscale_pdf(a.input, out, a.dpi, a.max_scale, a.ai)


if __name__ == "__main__":
    main()
