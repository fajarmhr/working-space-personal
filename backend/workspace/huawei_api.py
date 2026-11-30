"""Local-only, stateless LLD preview and script export. Credentials are not saved."""
import hashlib
import io
import json
import re
import zipfile
from urllib.parse import quote

from django.http import HttpResponse
from ninja import File, Form, Router
from ninja.errors import HttpError
from ninja.files import UploadedFile

from workspace import huawei_batch_ping, huawei_initial_config, huawei_lld, huawei_tdf, services


router = Router(tags=["Huawei workspace"])
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
XLSX_CONTENT_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _require_huawei() -> None:
    if not services.preferences().huawei_enabled:
        raise HttpError(403, "Aktifkan Huawei workspace di Pengaturan terlebih dahulu.")


def _upload(file: UploadedFile, subject: str = "LLD") -> bytes:
    _require_huawei()
    if not file.name or not file.name.lower().endswith(".xlsx"):
        raise HttpError(422, f"Pilih {subject} dalam format .xlsx.")
    return _file_bytes(file, subject)


def _file_bytes(file: UploadedFile, subject: str) -> bytes:
    if file.size > MAX_UPLOAD_BYTES:
        raise HttpError(413, f"Ukuran {subject} maksimal 10 MB.")
    data = file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HttpError(413, f"Ukuran {subject} maksimal 10 MB.")
    return data


def _options(value: str, *, max_length: int = 16_384) -> dict:
    if len(value) > max_length:
        raise HttpError(422, "Parameter generator terlalu besar.")
    try:
        result = json.loads(value)
    except (ValueError, RecursionError) as error:
        raise HttpError(422, "Parameter generator harus berupa JSON yang valid.") from error
    if not isinstance(result, dict):
        raise HttpError(422, "Parameter generator harus berupa objek JSON.")
    return result


def _generate(file: UploadedFile, options: str) -> dict:
    data = _upload(file)
    try:
        return huawei_lld.generate_package(data, _options(options))
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/inspect")
def inspect_lld(request, file: File[UploadedFile]):
    data = _upload(file)
    try:
        return huawei_lld.inspect_workbook(data)
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/generate")
def generate_lld(request, file: File[UploadedFile], options: Form[str]):
    return _generate(file, options)


def package_zip(package: dict) -> bytes:
    """Deterministic archive with source-free metadata and per-script checksums."""
    entries = []
    manifest = {
        "node": package["node"],
        "template_version": package.get("template_version", "1"),
        "source_sha256": package.get("source_sha256"),
        "readiness": package.get("readiness", "review_required"),
        "manual_steps": package.get("manual_steps", []),
        "execution_order": package.get("execution_order", []),
        "rollback_order": package.get("rollback_order", []),
        "files": [],
    }
    for item in package["files"]:
        name = item["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.() +\-]+\.(?:ini|txt)", name):
            raise ValueError("Nama hasil script tidak valid.")
        content = item["content"].encode("utf-8")
        entries.append((name, content))
        manifest["files"].append({
            "name": name, "sha256": hashlib.sha256(content).hexdigest(),
        })
    guidance = [
        "Huawei LLD change package", "",
        "Execution: Preparation 01 -> Execution 01 -> Verification 01; then the same stages in 02.",
        "Rollback: section rollback 02 first, then rollback 01; verify again afterwards.",
        "Run one section at a time. Do not paste an entire file including rollback.",
        "INI and TXT contain the same Huawei MML syntax.",
        "Keep scripts private: generated peer commands contain the supplied credential.", "",
        "Warnings / prerequisites:",
        *package.get("warnings", []), "", "Manual restoration / validation:",
        *package.get("manual_steps", []),
    ]
    entries.extend([
        ("README.txt", "\r\n".join(guidance).encode("utf-8")),
        ("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False).encode("utf-8")),
    ])
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries:
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, content)
    return buffer.getvalue()


@router.post("/download")
def download_lld(request, file: File[UploadedFile], options: Form[str]):
    package = _generate(file, options)
    # The UI fetches this body and names the downloaded Blob. An attachment
    # disposition may be consumed by a browser download handler before fetch.
    return HttpResponse(package_zip(package), content_type="application/zip")


@router.post("/tdf/inspect")
def inspect_tdf_lld(request, file: File[UploadedFile]):
    data = _upload(file)
    try:
        return huawei_tdf.inspect_tdf(data)
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/tdf/download")
def download_tdf_lld(request, file: File[UploadedFile], options: Form[str]):
    data = _upload(file)
    try:
        name, workbook = huawei_tdf.generate_tdf(data, _options(options))
    except ValueError as error:
        raise HttpError(422, str(error)) from error
    return HttpResponse(
        workbook, content_type=XLSX_CONTENT_TYPE,
        headers={"X-Ruang-Filename": quote(name, safe="")},
    )


@router.post("/initial-config/inspect")
def inspect_initial_lld(request, file: File[UploadedFile]):
    data = _upload(file)
    try:
        return huawei_initial_config.inspect_workbook(data)
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/initial-config/generate")
def generate_initial_lld(request, file: File[UploadedFile], options: Form[str]):
    data = _upload(file)
    try:
        return huawei_initial_config.generate_script(data, _options(options))
    except ValueError as error:
        raise HttpError(422, str(error)) from error


def _batch_ping_files(tdf: UploadedFile, ran: UploadedFile | None) -> tuple[bytes, bytes | None, str]:
    tdf_data = _upload(tdf, "TDF")
    if ran is None:
        return tdf_data, None, ""
    if not ran.name or not ran.name.lower().endswith((".txt", ".csv", ".xlsx")):
        raise HttpError(422, "Pilih daftar IP RAN dalam format .txt, .csv, atau .xlsx.")
    return tdf_data, _file_bytes(ran, "daftar IP RAN"), ran.name


@router.post("/batch-ping/inspect")
def inspect_batch_ping(request, tdf: File[UploadedFile], ran: File[UploadedFile | None] = None):
    inputs = _batch_ping_files(tdf, ran)
    try:
        return huawei_batch_ping.inspect_batch_ping(*inputs)
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/batch-ping/download")
def download_batch_ping(
    request, tdf: File[UploadedFile], options: Form[str], ran: File[UploadedFile | None] = None,
):
    inputs = _batch_ping_files(tdf, ran)
    try:
        name, content = huawei_batch_ping.export_batch_ping(*inputs, _options(options))
    except ValueError as error:
        raise HttpError(422, str(error)) from error
    return HttpResponse(
        content,
        content_type=XLSX_CONTENT_TYPE if name.endswith(".xlsx") else "text/plain; charset=utf-8",
        headers={"X-Ruang-Filename": quote(name, safe="")},
    )


@router.post("/batch-ping/om/script")
def preview_om_script(request, tdf: File[UploadedFile], options: Form[str]):
    data = _upload(tdf, "TDF")
    try:
        return huawei_batch_ping.preview_om_script(data, _options(options))
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/batch-ping/om/results")
def inspect_om_results(request, log: File[UploadedFile]):
    _require_huawei()
    data = _file_bytes(log, "log Ping OM")
    try:
        return huawei_batch_ping.inspect_om_results(data)
    except ValueError as error:
        raise HttpError(422, str(error)) from error


@router.post("/batch-ping/om/results/download")
def download_om_results(request, log: File[UploadedFile], options: Form[str]):
    _require_huawei()
    data = _file_bytes(log, "log Ping OM")
    try:
        settings = _options(options, max_length=huawei_batch_ping.MAX_COMMANDS * 20 + 32)
        workbook = huawei_batch_ping.export_om_results(data, settings)
    except ValueError as error:
        raise HttpError(422, str(error)) from error
    return HttpResponse(
        workbook,
        content_type=XLSX_CONTENT_TYPE,
        headers={"X-Ruang-Filename": "Ping_OM_Result.xlsx"},
    )
