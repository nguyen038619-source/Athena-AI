def dynamic(callback, state):
    while callback(state):
        state = callback(state)
    return state
