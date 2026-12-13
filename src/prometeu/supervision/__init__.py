"""Supervisão de processos worker; só depende de ``prometeu.document``."""

from prometeu.supervision.posix import PosixSupervisor

__all__ = ["PosixSupervisor"]
