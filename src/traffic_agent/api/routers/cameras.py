"""Consultation des caméras et de leurs lignes de comptage (configs/cameras.yaml)."""

from fastapi import APIRouter, HTTPException, status

from traffic_agent.api.deps import SettingsDep, UserDep
from traffic_agent.api.errors import problem_responses
from traffic_agent.api.schemas import CameraListOut, CameraOut, LineOut
from traffic_agent.config import CameraConfig, load_config

router = APIRouter(prefix="/api/v1/cameras", tags=["caméras"])


def _camera_out(camera: CameraConfig) -> CameraOut:
    return CameraOut(
        id=camera.id,
        description=camera.description,
        stride=camera.stride,
        classes=list(camera.classes),
        lines=[
            LineOut(id=line.id, x1=line.x1, y1=line.y1, x2=line.x2, y2=line.y2)
            for line in camera.lines
        ],
    )


@router.get(
    "",
    response_model=CameraListOut,
    summary="Lister les caméras configurées",
    responses=problem_responses(401),
)
def list_cameras(user: UserDep, settings: SettingsDep) -> CameraListOut:
    cameras = [_camera_out(cam) for cam in load_config(settings.cameras_config).cameras]
    return CameraListOut(items=cameras, total=len(cameras))


@router.get(
    "/{camera_id}",
    response_model=CameraOut,
    summary="Détails d'une caméra et de ses lignes de comptage",
    responses=problem_responses(401, 404),
)
def get_camera(user: UserDep, camera_id: str, settings: SettingsDep) -> CameraOut:
    try:
        camera = load_config(settings.cameras_config).camera(camera_id)
    except KeyError as exc:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, f"Caméra introuvable : « {camera_id} »"
        ) from exc
    return _camera_out(camera)
