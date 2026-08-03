"""Business-logic services.

Each service is a thin layer that wraps DB calls + emits domain events.
Keep routers thin — they translate HTTP <-> service calls.
"""
