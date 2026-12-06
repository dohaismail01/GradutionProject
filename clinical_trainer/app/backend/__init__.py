"""Backend layer (accounts, database, ownership) on top of Farah's AI part.

Nothing in here changes the clinical logic: it stores Farah's Pydantic state in a database,
adds login and ownership, and calls her `TrainerService` methods unchanged.
"""
