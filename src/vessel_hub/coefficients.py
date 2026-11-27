from collections.abc import Callable
from uuid import UUID

from azure.core.exceptions import ResourceExistsError
from offshore_decision_tools.object_storage.blob_object_storage import (
    BlobObjectStorage,
)
from offshore_decision_tools.object_storage.object_storage import (
    ObjectNotFoundError,
    ObjectStorage,
)
from offshore_decision_tools.vessel import (
    EnvironmentalLoadCoefficients,
    MeanWaveDriftCoefficients,
)

Coefficients = EnvironmentalLoadCoefficients | MeanWaveDriftCoefficients


class CoefficientStore:
    """Coefficient arrays as JSON objects in object storage, one object per dataset.

    The database holds the dataset metadata and the object path.
    """

    def __init__(
        self, storage: ObjectStorage, prepare: Callable[[], None] | None = None
    ) -> None:
        self._storage = storage
        self._prepare = prepare

    @staticmethod
    def path(dataset_id: UUID) -> str:
        return f"coefficients/{dataset_id}.json"

    def write(self, dataset_id: UUID, coefficients: Coefficients) -> str:
        if self._prepare is not None:
            self._prepare()
            self._prepare = None
        path = self.path(dataset_id)
        self._storage.create_object(
            path, coefficients.model_dump_json().encode(), overwrite=True
        )
        return path

    def read[T: Coefficients](self, path: str, model: type[T]) -> T:
        "Raises `ObjectNotFoundError` when no object is stored at the path."
        return model.model_validate_json(self._storage.read_object(path))

    def delete(self, path: str) -> None:
        "Delete the object. A missing object is not an error."
        try:
            if self._storage.object_exists(path):
                self._storage.delete_object(path)
        except ObjectNotFoundError:
            pass


def blob_coefficient_store(connection_string: str, container: str) -> CoefficientStore:
    """A store on Azure Blob Storage (Azurite locally).

    The store creates the container before the first write, so the app starts
    also when the storage service is not up yet.
    """
    storage = BlobObjectStorage(connection_string, container)

    def create_container() -> None:
        try:
            storage.blob_service_client.create_container(container)
        except ResourceExistsError:
            pass

    return CoefficientStore(storage, prepare=create_container)
