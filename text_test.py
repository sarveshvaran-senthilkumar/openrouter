# import sys
# from openrouter import ask_text, describe


# def main():
#     print(f"[{describe('text')}]\n")

#     # Usage: python text_chat.py "your question"   (one-shot)
#     #        python text_chat.py                    (interactive)
#     if len(sys.argv) > 1:
#         print(ask_text(" ".join(sys.argv[1:])))
#         return

#     print("Type a question (or 'exit' to quit).\n")
#     while True:
#         q = input("You: ").strip()
#         if q.lower() in ("exit", "quit", ""):
#             break
#         print("\nAssistant:", ask_text(q), "\n")


# if __name__ == "__main__":
#     main()

    