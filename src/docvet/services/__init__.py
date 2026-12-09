"""Lógica de negocio (sin Qt).

Convención: los servicios hacen ``flush()`` pero no ``commit()``; quien los
llama (la interfaz) decide cuándo confirmar la transacción.
"""
