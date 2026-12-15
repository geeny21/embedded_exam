import os
import re
import json
import glob
import fitz  # PyMuPDF

# 1. 경로 설정 (C:\exam 폴더 기준)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PDF_FOLDER = BASE_DIR  # PDF 파일들이 있는 폴더 (현재 C:\exam)
IMAGE_DIR = os.path.join(BASE_DIR, "images")
OUTPUT_JSON = os.path.join(BASE_DIR, "questions.json")

os.makedirs(IMAGE_DIR, exist_ok=True)


def extract_answers_from_page(page_text: str) -> dict:
    """페이지 하단의 '정답' 줄에서 문항 번호와 정답(1~4)을 매핑합니다."""
    answers = {}
    lines = page_text.splitlines()
    for line in lines:
        if "정답" in line:
            # 원문자(①②③④) 및 숫자 정규화
            normalized = (
                line.replace("①", " 1 ")
                .replace("②", " 2 ")
                .replace("③", " 3 ")
                .replace("④", " 4 ")
                .replace("(", " ")
                .replace(")", " ")
            )
            # '정답' 단어 제거 후 숫자만 추출
            normalized = re.sub(r"정답", "", normalized)
            tokens = re.findall(r"\d+", normalized)

            # 보통 '문항번호(2자리) + 정답(1자리)' 또는 붙여쓰기(예: '14' -> 1번 답 4) 형태 처리
            i = 0
            while i < len(tokens):
                tok = tokens[i]
                if len(tok) == 2 and tok[1] in "1234" and int(tok[0]) in range(1, 10):
                    # 예: "14" -> 1번 문항 정답 4
                    q_num = int(tok[0])
                    ans = int(tok[1])
                    answers[q_num] = ans
                    i += 1
                elif len(tok) == 3 and tok[2] in "1234" and int(tok[:2]) in range(10, 61):
                    # 예: "132" -> 13번 문항 정답 2
                    q_num = int(tok[:2])
                    ans = int(tok[2])
                    answers[q_num] = ans
                    i += 1
                elif i + 1 < len(tokens) and tokens[i + 1] in ["1", "2", "3", "4"]:
                    q_num = int(tok)
                    ans = int(tokens[i + 1])
                    if 1 <= q_num <= 60:
                        answers[q_num] = ans
                    i += 2
                else:
                    i += 1
    return answers


def crop_graphic_in_region(page: fitz.Page, clip_rect: fitz.Rect, save_path: str) -> str | None:
    """지정된 영역(clip_rect) 내에 회로도/파형 등 그림 요소가 있으면 고해상도 PNG로 저장합니다."""
    graphic_rects = []

    # 1) 비트맵 이미지 영역 탐색
    for img in page.get_images(full=True):
        xref = img[0]
        for rect in page.get_image_rects(xref):
            if clip_rect.intersects(rect):
                intersected = rect & clip_rect
                if intersected.width > 15 and intersected.height > 15:
                    graphic_rects.append(intersected)

    # 2) 벡터 드로잉(회로선, 게이트 기호, 파형 그래프 등) 영역 탐색
    for drawing in page.get_drawings():
        rect = drawing["rect"]
        # 페이지 외곽 테두리나 단순 구분선 제외
        if rect.width > page.rect.width * 0.45 or rect.height > page.rect.height * 0.5:
            continue
        if clip_rect.intersects(rect):
            intersected = rect & clip_rect
            if intersected.width > 5 or intersected.height > 5:
                graphic_rects.append(intersected)

    if not graphic_rects:
        return None

    # 영역 내 모든 그래픽 요소를 하나의 바운딩 박스로 병합
    merged = graphic_rects[0]
    for r in graphic_rects[1:]:
        merged |= r

    # 너무 작은 노이즈(밑줄, 점 등) 제외
    if merged.width < 30 or merged.height < 25:
        return None

    # 여백(padding) 추가 후 페이지 범위 내로 제한
    merged.x0 = max(clip_rect.x0, merged.x0 - 6)
    merged.y0 = max(clip_rect.y0, merged.y0 - 6)
    merged.x1 = min(clip_rect.x1, merged.x1 + 6)
    merged.y1 = min(clip_rect.y1, merged.y1 + 6)

    pix = page.get_pixmap(clip=merged, dpi=200)
    pix.save(save_path)
    return f"./images/{os.path.basename(save_path)}"


def parse_pdf(pdf_path: str) -> list:
    doc = fitz.open(pdf_path)
    exam_name = os.path.splitext(os.path.basename(pdf_path))[0]
    extracted_questions = []

    for page_idx, page in enumerate(doc):
        page_rect = page.rect
        mid_x = page_rect.width / 2
        top_margin = 55
        bottom_margin = page_rect.height - 45

        page_answers = extract_answers_from_page(page.get_text("text"))

        # 좌/우 2단 영역 정의
        columns = [
            fitz.Rect(20, top_margin, mid_x - 5, bottom_margin),
            fitz.Rect(mid_x + 5, top_margin, page_rect.width - 20, bottom_margin),
        ]

        for col_idx, col_rect in enumerate(columns):
            blocks = page.get_text("blocks", clip=col_rect)
            # y좌표 기준 위에서 아래로 정렬
            blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))

            # 문항 시작 블록 탐색 (예: "01 ", "04 ", "57 ")
            q_starts = []
            for idx, b in enumerate(blocks):
                text = b[4].strip()
                m = re.match(r"^(\d{2})\s+(.+)", text, re.DOTALL)
                if m and 1 <= int(m.group(1)) <= 60:
                    q_starts.append((idx, int(m.group(1)), b[1]))

            for q_i, (block_idx, q_num, start_y) in enumerate(q_starts):
                end_y = (
                    q_starts[q_i + 1][2] - 4
                    if q_i + 1 < len(q_starts)
                    else bottom_margin
                )
                next_block_idx = (
                    q_starts[q_i + 1][0] if q_i + 1 < len(q_starts) else len(blocks)
                )

                q_blocks = blocks[block_idx:next_block_idx]
                full_q_text = "\n".join(b[4].strip() for b in q_blocks)

                # 문제 / 해설 분리
                if "해설" in full_q_text:
                    q_part, exp_part = full_q_text.split("해설", 1)
                    exp_y = next((b[1] for b in q_blocks if "해설" in b[4]), end_y)
                else:
                    q_part, exp_part = full_q_text, ""
                    exp_y = end_y

                # 문제 지문과 ①~④ 선지 분리
                opt_split = re.split(r"(?=[①②③④])", q_part)
                question_text = re.sub(r"^\d{2}\s+", "", opt_split[0]).strip()

                options = []
                symbol_map = {"①": 1, "②": 2, "③": 3, "④": 4}
                for raw_opt in opt_split[1:]:
                    raw_opt = raw_opt.strip()
                    if raw_opt and raw_opt[0] in symbol_map:
                        num = symbol_map[raw_opt[0]]
                        opt_txt = raw_opt[1:].strip()
                        options.append({"number": num, "text": opt_txt, "image": None})

                # 누락된 선지 번호 보완 (그림으로만 된 선지 대비)
                existing_nums = {o["number"] for o in options}
                for n in range(1, 5):
                    if n not in existing_nums:
                        options.append({"number": n, "text": "", "image": None})
                options.sort(key=lambda x: x["number"])

                # 문제 영역 내 그림(회로도, 파형, 선지 그림 등) 크롭
                q_region = fitz.Rect(col_rect.x0, start_y, col_rect.x1, exp_y)
                q_img_file = os.path.join(IMAGE_DIR, f"{exam_name}_{q_num:02d}_q.png")
                q_image_rel = crop_graphic_in_region(page, q_region, q_img_file)

                # 해설 영역 내 그림 크롭
                exp_image_rel = None
                if exp_y < end_y:
                    exp_region = fitz.Rect(col_rect.x0, exp_y, col_rect.x1, end_y)
                    exp_img_file = os.path.join(IMAGE_DIR, f"{exam_name}_{q_num:02d}_exp.png")
                    exp_image_rel = crop_graphic_in_region(page, exp_region, exp_img_file)

                extracted_questions.append({
                    "id": f"{exam_name}_{q_num:02d}",
                    "source_exam": exam_name,
                    "question_number": q_num,
                    "question_text": question_text,
                    "question_image": q_image_rel,
                    "options": options,
                    "answer": page_answers.get(q_num),
                    "explanation_text": exp_part.strip(),
                    "explanation_image": exp_image_rel,
                })

    return extracted_questions


def main():
    pdf_files = glob.glob(os.path.join(PDF_FOLDER, "*.pdf"))
    if not pdf_files:
        print(f"[안내] {PDF_FOLDER} 폴더에 PDF 파일이 없습니다. PDF 파일을 넣고 다시 실행하세요.")
        return

    all_questions = []
    for pdf_path in sorted(pdf_files):
        print(f"추출 중: {os.path.basename(pdf_path)} ...")
        questions = parse_pdf(pdf_path)
        all_questions.extend(questions)
        print(f"  -> {len(questions)}개 문항 추출 완료")

    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(all_questions, f, ensure_ascii=False, indent=2)

    print(f"\n[완료] 총 {len(all_questions)}개 문항이 '{OUTPUT_JSON}'에 저장되었습니다.")
    print(f"[완료] 추출된 그림 파일은 '{IMAGE_DIR}' 폴더에 저장되었습니다.")


if __name__ == "__main__":
    main()