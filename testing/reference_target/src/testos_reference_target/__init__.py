def run() -> None:
    import uvicorn

    uvicorn.run("testos_reference_target.main:app", host="0.0.0.0", port=9001)


if __name__ == "__main__":
    run()
