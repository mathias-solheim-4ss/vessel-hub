"""Errors of the hosting service. ODT owns the reader errors (`VesselNotFound` etc.)."""


class DatasetNotFound(KeyError):
    "No published revision refers to the coefficient dataset ID."


class Conflict(Exception):
    "The write clashes with data that the service already holds."


class InvalidRequest(ValueError):
    "The request is well-formed JSON, but the service cannot accept it."
