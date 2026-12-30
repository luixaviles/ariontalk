import os

import uvicorn
from dotenv import load_dotenv

from ariontalk_token_server.app import create_token_app


def main() -> None:
    load_dotenv()
    port = int(os.environ.get("PORT") or "3001")
    host = os.environ.get("HOST") or "0.0.0.0"
    app = create_token_app()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
