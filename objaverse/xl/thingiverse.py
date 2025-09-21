"""Script to download 3D objects from Thingiverse."""

import multiprocessing
import os
import tempfile
from multiprocessing import Pool
from typing import Callable, Dict, Optional, Tuple

import fsspec
import pandas as pd
import requests
from loguru import logger
from tqdm import tqdm

from objaverse.utils import get_file_hash, get_uid_from_str
from objaverse.xl.abstract import ObjaverseSource


class ThingiverseDownloader(ObjaverseSource):
    """Script to download objects from Thingiverse."""

    @classmethod
    def get_annotations(
        cls, download_dir: str = "~/.objaverse", refresh: bool = False
    ) -> pd.DataFrame:
        """Loads the Thingiverse Object Metadata dataset as a Pandas DataFrame.

        Args:
            download_dir (str, optional): Directory to download the parquet metadata
                file. Supports all file systems supported by fsspec. Defaults to
                "~/.objaverse".
            refresh (bool, optional): Whether to refresh the annotations by downloading
                them from the remote source. Defaults to False.

        Returns:
            pd.DataFrame: Thingiverse Object Metadata dataset as a Pandas DataFrame with
                columns for the object metadata.
        """
        filename = os.path.join(download_dir, "thingiverse", "thingiverse.parquet")
        fs, path = fsspec.core.url_to_fs(filename)
        fs.makedirs(os.path.dirname(path), exist_ok=True)

        # download the parquet file if it doesn't exist
        if refresh or not fs.exists(path):
            url = "https://huggingface.co/datasets/allenai/objaverse-xl/resolve/main/thingiverse/thingiverse.parquet"
            logger.info(f"Downloading {url} to {filename}")
            try:
                response = requests.get(url)
                response.raise_for_status()
                with fs.open(path, "wb") as file:
                    file.write(response.content)
            except Exception as e:
                logger.warning(f"Failed to download Thingiverse metadata: {e}")
                # Return empty DataFrame if download fails
                return pd.DataFrame()

        try:
            # load the parquet file with fsspec
            with fs.open(path) as f:
                df = pd.read_parquet(f)
            return df
        except Exception as e:
            logger.warning(f"Failed to load Thingiverse metadata: {e}")
            return pd.DataFrame()

    @classmethod
    def get_alignment_annotations(
        cls, download_dir: str = "~/.objaverse", refresh: bool = False
    ) -> pd.DataFrame:
        """Loads the 3D object metadata that was used for alignment fine-tuning.

        Args:
            download_dir (str, optional): Directory to download the parquet metadata
                file. Supports all file systems supported by fsspec. Defaults to
                "~/.objaverse".
            refresh (bool, optional): Whether to refresh the annotations by downloading
                them from the remote source. Defaults to False.

        Returns:
            pd.DataFrame: Metadata of the 3D objects as a Pandas DataFrame with columns
                for the object "fileIdentifier", "license", "source", "fileType",
                "sha256", and "metadata".
        """
        logger.info("Thingiverse objects weren't used during alignment annotations")
        return pd.DataFrame()

    @classmethod
    def _download_thingiverse_object(
        cls,
        file_identifier: str,
        download_dir: Optional[str],
        expected_sha256: str,
        handle_found_object: Optional[Callable],
        handle_modified_object: Optional[Callable],
        handle_missing_object: Optional[Callable],
    ) -> Tuple[str, Optional[str]]:
        """Downloads a Thingiverse Object from a URL.

        Args:
            file_identifier (str): URL to download the Thingiverse Object from.
            download_dir (Optional[str]): Directory to download the Thingiverse Object
                to. Supports all file systems supported by fsspec. If None, the
                Thingiverse Object will be deleted after it is downloaded and processed
                with the handler functions.
            expected_sha256 (str): The expected SHA256 of the contents of the downloaded
                Thingiverse Object.
            handle_found_object (Optional[Callable]): Called when an object is
                successfully found and downloaded. Here, the object has the same sha256
                as the one that was downloaded with Objaverse-XL. If None, the object
                will be downloaded, but nothing will be done with it.
            handle_modified_object (Optional[Callable]): Called when a modified object
                is found and downloaded. Here, the object is successfully downloaded,
                but it has a different sha256 than the one that was downloaded with
                Objaverse-XL. This is not expected to happen very often, because the
                same commit hash is used for each repo. If None, the object will be
                downloaded, but nothing will be done with it.
            handle_missing_object (Optional[Callable]): Called when an object that is
                in Objaverse-XL is not found. Here, it is likely that the repository
                was deleted or renamed. If None, nothing will be done with the missing
                object.

        Returns:
            Tuple[str, Optional[str]]: The file identifier and the path to the
                downloaded Thingiverse Object. If the download was unsuccessful, the
                path will be None.
        """
        uid = get_uid_from_str(file_identifier)
        
        try:
            # Download the object
            response = requests.get(file_identifier, timeout=30)
            response.raise_for_status()
            
            # Create temporary file to store the download
            with tempfile.NamedTemporaryFile(delete=False, suffix=".stl") as tmp_file:
                tmp_file.write(response.content)
                tmp_path = tmp_file.name
            
            # Verify SHA256
            actual_sha256 = get_file_hash(tmp_path)
            
            if download_dir is not None:
                # Move to final location
                fs, path = fsspec.core.url_to_fs(download_dir)
                final_path = os.path.join(download_dir, "thingiverse", f"{uid}.stl")
                fs.makedirs(os.path.dirname(final_path), exist_ok=True)
                
                # Copy the file to the final location
                with open(tmp_path, 'rb') as src, fs.open(final_path, 'wb') as dst:
                    dst.write(src.read())
                
                # Clean up temp file
                os.unlink(tmp_path)
                local_path = final_path
            else:
                local_path = tmp_path
            
            # Handle the result based on SHA256 match
            if actual_sha256 == expected_sha256:
                if handle_found_object is not None:
                    handle_found_object(
                        local_path=local_path,
                        file_identifier=file_identifier,
                        sha256=actual_sha256,
                        metadata={"uid": uid}
                    )
            else:
                if handle_modified_object is not None:
                    handle_modified_object(
                        local_path=local_path,
                        file_identifier=file_identifier,
                        new_sha256=actual_sha256,
                        old_sha256=expected_sha256,
                        metadata={"uid": uid}
                    )
            
            return file_identifier, local_path
            
        except Exception as e:
            logger.warning(f"Failed to download {file_identifier}: {e}")
            if handle_missing_object is not None:
                handle_missing_object(
                    file_identifier=file_identifier,
                    sha256=expected_sha256,
                    metadata={"uid": uid, "error": str(e)}
                )
            return file_identifier, None

    @classmethod
    def download_objects(
        cls,
        objects: pd.DataFrame,
        download_dir: Optional[str] = "~/.objaverse",
        processes: Optional[int] = None,
        handle_found_object: Optional[Callable] = None,
        handle_modified_object: Optional[Callable] = None,
        handle_missing_object: Optional[Callable] = None,
        **kwargs
    ) -> Dict[str, str]:
        """Download the specified Thingiverse objects.

        Args:
            objects (pd.DataFrame): Thingiverse objects to download. Must have columns
                for the object "fileIdentifier" and "sha256".
            download_dir (Optional[str], optional): Directory to download the
                Thingiverse objects to. Supports all file systems supported by fsspec.
                If None, the objects will be deleted after they are downloaded and
                processed with the handler functions. Defaults to "~/.objaverse".
            processes (Optional[int], optional): Number of processes to use for
                downloading. If None, will use the number of CPUs on the machine.
                Defaults to None.
            handle_found_object (Optional[Callable], optional): Called when an object
                is successfully found and downloaded. Here, the object has the same
                sha256 as the one that was downloaded with Objaverse-XL. If None, the
                object will be downloaded, but nothing will be done with it.
            handle_modified_object (Optional[Callable], optional): Called when a
                modified object is found and downloaded. Here, the object is
                successfully downloaded, but it has a different sha256 than the one
                that was downloaded with Objaverse-XL. If None, the object will be
                downloaded, but nothing will be done with it.
            handle_missing_object (Optional[Callable], optional): Called when an
                object that is in Objaverse-XL is not found. Here, it is likely that
                the repository was deleted or renamed. If None, nothing will be done
                with the missing object.

        Returns:
            Dict[str, str]: A dictionary that maps from the "fileIdentifier" to the
                path of the downloaded object.
        """
        if processes is None:
            processes = multiprocessing.cpu_count()

        if len(objects) == 0:
            return {}

        logger.info(f"Downloading {len(objects)} Thingiverse objects with {processes} processes")

        # Prepare arguments for parallel processing
        download_args = [
            (
                row["fileIdentifier"],
                download_dir,
                row["sha256"],
                handle_found_object,
                handle_modified_object,
                handle_missing_object,
            )
            for _, row in objects.iterrows()
        ]

        # Download objects in parallel
        downloaded_objects = {}
        if processes == 1:
            # Single process
            for args in tqdm(download_args, desc="Downloading Thingiverse objects"):
                file_identifier, local_path = cls._download_thingiverse_object(*args)
                if local_path is not None:
                    downloaded_objects[file_identifier] = local_path
        else:
            # Multi process
            with Pool(processes) as pool:
                results = list(
                    tqdm(
                        pool.starmap(cls._download_thingiverse_object, download_args),
                        desc="Downloading Thingiverse objects",
                        total=len(download_args),
                    )
                )
                for file_identifier, local_path in results:
                    if local_path is not None:
                        downloaded_objects[file_identifier] = local_path

        logger.info(f"Downloaded {len(downloaded_objects)} Thingiverse objects")
        return downloaded_objects
