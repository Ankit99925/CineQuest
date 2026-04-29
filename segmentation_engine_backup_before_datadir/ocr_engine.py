import cv2
import pytesseract

# Optional: set path if needed (usually not needed in WSL)
# pytesseract.pytesseract.tesseract_cmd = "/usr/bin/tesseract"

def extract_text(image_path):
    image = cv2.imread(image_path)

    if image is None:
        print("Error: Could not load image")
        return

    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    text = pytesseract.image_to_string(gray)

    return text


if __name__ == "__main__":
    img_path = "/home/bhopali/cinequest/test_frame.png"  # change if needed
    result = extract_text(img_path)

    print("=== OCR OUTPUT ===")
    print(result)
