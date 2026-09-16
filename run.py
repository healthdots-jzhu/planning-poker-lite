from planning_poker import create_app

app = create_app()

if __name__ == "__main__":
    # debug=False: the reloader would wipe the in-memory rooms.
    app.run(host="0.0.0.0", port=5000, debug=False, threaded=True)
