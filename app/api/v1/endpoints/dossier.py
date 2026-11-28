"""API Router untuk Ekspor Executive Audit Dossier & Compliance Report."""

from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import HTMLResponse

from app.api.deps import verify_api_key
from app.schemas.common import StandardResponse
from app.schemas.dossier import DossierExportRequest, ExecutiveDossierPayload
from app.services.dossier_exporter import DossierExporterService

router = APIRouter()


@router.post(
    "/export",
    summary="Export Executive Audit Dossier (JSON / XLSX / HTML)",
    description="Menghasilkan berkas audit resmi bertanda tangan digital SHA-256 yang memuat sintesis temuan, verifikasi matematika, bukti grounding fisik/bbox, dan relasi regulasi."
)
async def export_audit_dossier(
    req: DossierExportRequest,
    _api_key: Optional[str] = Depends(verify_api_key)
):
    """Mengekspor berkas dossier audit kepatuhan dalam format JSON, Excel (XLSX), atau HTML cetak."""
    try:
        dossier = DossierExporterService.compile_dossier(req)
        fmt = req.format.lower().strip()

        if fmt == "xlsx":
            xlsx_bytes = DossierExporterService.export_xlsx(dossier)
            filename = f"{dossier.dossier_id}.xlsx"
            return Response(
                content=xlsx_bytes,
                media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                headers={
                    "Content-Disposition": f"attachment; filename={filename}",
                    "X-Dossier-ID": dossier.dossier_id,
                    "X-Digital-Signature": dossier.digital_signature_sha256
                }
            )

        elif fmt == "html":
            html_content = DossierExporterService.export_html(dossier)
            return HTMLResponse(
                content=html_content,
                headers={
                    "X-Dossier-ID": dossier.dossier_id,
                    "X-Digital-Signature": dossier.digital_signature_sha256
                }
            )

        # Default: JSON format
        return StandardResponse(
            success=True,
            message="Executive Audit Dossier berhasil disusun dengan segel digital anti-tamper.",
            data=dossier.model_dump()
        )

    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail=f"Gagal mengompilasi dossier audit: {str(e)}"
        )
