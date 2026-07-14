import os
import webbrowser

HOST = os.getenv('CHAT_HOST', '127.0.0.1')
PORT = int(os.getenv('CHAT_PORT', '5000'))


def main():
    url = f'http://{HOST}:{PORT}'
    print(f'Open this URL in your browser to chat: {url}')

    try:
        webbrowser.open(url)
    except webbrowser.Error:
        pass


if __name__ == '__main__':
    main()
