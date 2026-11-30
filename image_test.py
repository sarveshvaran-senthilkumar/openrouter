# import os
# import sys
# import time
# from dotenv import load_dotenv
# from openrouter import ask_image, describe

# load_dotenv()

# # Usage: python image_chat.py [path\to\image.jpg]   (defaults to IMAGE_PATH in .env)
# IMAGE_PATH = sys.argv[1] if len(sys.argv) > 1 else os.environ["IMAGE_PATH"]

# PROMPT = """Analyze this image carefully.

# Provide:
# 1. A detailed description of everything visible.
# 2. Important objects and their characteristics.
# 3. Text or numbers visible in the image.
# 4. Spatial relationships between objects.
# 5. Any abnormalities or unusual details.
# 6. Anything you are uncertain about.

# Do not invent details that are not visible."""

# if __name__ == "__main__":
#     print(f"[{describe('image')}]")
#     print(f"Image: {IMAGE_PATH}\nAnalyzing image...\n")

#     start = time.time()
#     answer = ask_image(IMAGE_PATH, PROMPT, max_tokens=256, temperature=0.0)
#     elapsed = time.time() - start

#     print("=" * 60)
#     print("RESPONSE")
#     print("=" * 60)
#     print(answer)
#     print("\n" + "=" * 60)
#     print(f"Inference time: {elapsed:.2f} seconds")
#     print("=" * 60)