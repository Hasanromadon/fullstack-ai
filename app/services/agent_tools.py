"""Daftar tool functions untuk Agent Service dengan validasi input batas aman."""

from langchain_core.tools import tool
from app.services.agent_repositories import order_repo, inventory_repo


@tool
def calculate_tax_and_salary(base_salary: float, tax_percentage: float) -> str:
    """Gunakan fungsi ini untuk menghitung gaji bersih setelah potongan pajak secara presisi dalam Rupiah."""
    if base_salary < 0:
        return f"Validasi Gagal: Gaji pokok tidak boleh bernilai negatif (diterima: Rp {base_salary:,.2f})."
    if tax_percentage < 0 or tax_percentage > 100:
        return f"Validasi Gagal: Persentase pajak harus berada dalam rentang 0% hingga 100% (diterima: {tax_percentage}%)."

    tax_amount = base_salary * (tax_percentage / 100.0)
    net_salary = base_salary - tax_amount
    return f"Gaji Pokok: Rp {base_salary:,.2f}, Potongan Pajak ({tax_percentage}%): Rp {tax_amount:,.2f}, Gaji Bersih: Rp {net_salary:,.2f}"


@tool
def check_order_status(order_id: str) -> str:
    """Gunakan fungsi ini untuk memeriksa status pengiriman pesanan atau paket di sistem database e-commerce."""
    clean_id = order_id.strip().upper()
    if not clean_id:
        return "Validasi Gagal: Nomor pesanan (order_id) tidak boleh kosong."

    order = order_repo.find_by_id(clean_id)
    if not order:
        return f"Pesanan {order_id} tidak ditemukan di database."

    info = f"Status: {order.status}."
    if order.courier and order.courier not in order.status:
        info += f" Kurir: {order.courier}."
    if order.estimated_arrival:
        info += f" Estimasi tiba: {order.estimated_arrival}."
    if order.details:
        info += f" {order.details}."
    return info


@tool
def check_inventory_stock(product_sku: str) -> str:
    """Gunakan fungsi ini untuk memeriksa sisa stok barang di gudang berdasarkan SKU."""
    clean_sku = product_sku.strip().upper()
    if not clean_sku:
        return "Validasi Gagal: SKU produk tidak boleh kosong."

    item = inventory_repo.find_by_sku(clean_sku)
    if not item:
        return f"Produk dengan SKU {product_sku} tidak terdaftar di gudang."

    if item.stock <= 0:
        return f"Stok HABIS (Out of stock). Restock estimasi minggu depan. Harga: Rp {item.unit_price:,.2f}"

    return f"Stok tersedia: {item.stock} unit di {item.warehouse}. Harga: Rp {item.unit_price:,.2f}"


@tool
def calculate_order_cost(quantity: int, unit_price: float, tax_percentage: float = 11.0, discount_amount: float = 0.0) -> str:
    """Gunakan fungsi ini untuk menghitung subtotal pembelian, diskon, pajak PPN, dan total tagihan akhir secara presisi dalam Rupiah."""
    if quantity <= 0:
        return f"Validasi Gagal: Kuantitas pemesanan harus lebih besar dari 0 (diterima: {quantity})."
    if unit_price < 0:
        return f"Validasi Gagal: Harga satuan tidak boleh bernilai negatif (diterima: Rp {unit_price:,.2f})."
    if discount_amount < 0:
        return f"Validasi Gagal: Nilai diskon tidak boleh bernilai negatif (diterima: Rp {discount_amount:,.2f})."
    if tax_percentage < 0 or tax_percentage > 100:
        return f"Validasi Gagal: Persentase pajak harus berada dalam rentang 0% hingga 100% (diterima: {tax_percentage}%)."

    subtotal = quantity * unit_price
    effective_discount = min(discount_amount, subtotal)
    discount_note = ""
    if discount_amount > subtotal:
        discount_note = f" (Catatan: Nilai diskon melebihi subtotal, disesuaikan maksimal Rp {subtotal:,.2f})"

    after_discount = subtotal - effective_discount
    tax_amount = after_discount * (tax_percentage / 100.0)
    grand_total = after_discount + tax_amount
    return (
        f"Kuantitas: {quantity} unit, Harga Satuan: Rp {unit_price:,.2f}, Subtotal: Rp {subtotal:,.2f}, "
        f"Diskon: Rp {effective_discount:,.2f}{discount_note}, Pajak ({tax_percentage}%): Rp {tax_amount:,.2f}, "
        f"Grand Total: Rp {grand_total:,.2f}"
    )


@tool
async def search_company_knowledge_base(query: str) -> str:
    """Gunakan fungsi ini untuk mencari dokumen pengetahuan resmi perusahaan, kebijakan operasional, aturan cuti, WFH, tunjangan kesehatan/kacamata, dan SOP internal."""
    clean_query = query.strip()
    if not clean_query:
        return "Validasi Gagal: Kueri pencarian dokumen tidak boleh kosong."

    from app.api.deps import get_rag_service
    from app.schemas.rag import RAGQueryRequest
    rag_svc = get_rag_service()
    res_data, _ = await rag_svc.query_rag(RAGQueryRequest(question=clean_query, top_k=2))

    if "tidak ditemukan" in res_data.answer.lower() or "anomali keamanan" in res_data.answer.lower():
        return f"Hasil pencarian: {res_data.answer}"

    sources_summary = ", ".join(s.metadata.get("source", "Internal") for s in res_data.sources)
    return (
        f"Temuan Dokumen Resmi: {res_data.answer}\n"
        f"Referensi Dokumen: {sources_summary if sources_summary else 'Internal'}"
    )
