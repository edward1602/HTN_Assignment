# Báo cáo bài tập lớn môn Hệ thống nhúng

Đề tài: **Hệ thống giám sát bãi đỗ xe thông minh**. Nội dung được chuyển từ `docs/BaoCao_BTL_IoT.docx`, giữ bố cục sáu chương, hình ảnh, bảng, khung code và tài liệu tham khảo. Bản Word gốc không bị ghi đè.

Giảng viên hướng dẫn: **TS. Nguyễn Hòa Hưng**.

| Họ và tên | MSSV | Đóng góp |
| --- | --- | --- |
| Đoàn Duy Khanh | 2311488 | 100% |
| Nguyễn Minh Khôi | 2311684 | 100% |
| Đỗ Minh Sang | 2312930 | 100% |
| Nguyễn Nhật Tiến | 2313437 | 100% |

## Cấu trúc

- `HCMUT_Report_Template - Reference/report.tex`: file chính, thông tin bìa và thứ tự các chương.
- `HCMUT_Report_Template - Reference/hcmut-report.cls`: định dạng A4, bìa, header/footer và đánh số theo mẫu HCMUT.
- `HCMUT_Report_Template - Reference/chapters/Source/`: sáu chương, thông tin báo cáo, phân công công việc, họp nhóm, danh mục từ viết tắt và tài liệu tham khảo.
- `HCMUT_Report_Template - Reference/graphics/report/`: các hình được chuyển từ Word; `architecture.pdf` là sơ đồ kiến trúc dạng vector, có source `architecture.tex` đi kèm.
- `latex-toolchain/`: TinyTeX portable và các thư viện cục bộ.
- `build/report.pdf`: báo cáo đã biên dịch.

Các bảng dùng nền trắng và đường kẻ đơn giản. Danh sách dùng dấu gạch ngang; code/lệnh có khung riêng. Mục lục, danh mục hình, danh mục bảng và các tham chiếu được LaTeX cập nhật khi build.

## Build local

Từ thư mục gốc kho mã nguồn `HTN_Assignment` (workspace hiện tại vẫn có tên `IoT_Assignment`), chạy trong PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\DAMH-KTMT\build_report.ps1
```

Hoặc khi đang ở thư mục `DAMH-KTMT`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build_report.ps1
```

Kết quả: `build/report.pdf`. Khi build lỗi, xem `build/report.log`. Không cần chạy lại bước chuyển Word để biên dịch báo cáo.

Trên máy đang có TinyTeX portable, script dùng ổ tạm **R:**, gọi `latexmk` với pdfLaTeX rồi tự gỡ ánh xạ; ổ R: cần đang trống. Toolchain portable không được đưa lên Git. Khi clone repo trên máy khác, cài TeX Live hoặc MiKTeX có `latexmk` và `pdflatex` trong PATH; script sẽ dùng bản cài hệ thống. Bản báo cáo hiện tại dùng `fvextra` cho khung code, không cần chạy Python hay minted khi build.

Các gói cần có gồm `vntex`, `booktabs`, `natbib`, `longtable`, `enumitem`, `float`, `pdflscape`, `placeins`, `needspace`, `fvextra` và `adjustbox`, cùng các gói LaTeX cơ bản được nạp bởi class HCMUT.

## Chỉnh sửa

Chỉnh nội dung trực tiếp trong các file `.tex` của `chapters/Source/`. Dùng `\label` và `\ref` cho hình/bảng, `\cite{ref1}` đến `\cite{ref14}` cho tài liệu tham khảo. Danh mục tham khảo nằm trong `tai_lieu_tham_khao.tex` và được biên dịch cùng báo cáo, không cần BibTeX riêng.

Mục ánh xạ công nghệ và các phần tự đánh giá theo thang điểm đã được bỏ; danh sách tính năng hệ thống F01–F10 vẫn được giữ. Chương 2 còn bốn mục chính; danh sách thiết bị là mục 2.4. Không thay đổi firmware hoặc các luồng hoạt động của hệ thống.

## Đưa lên Prism hoặc Overleaf

Tải nội dung `HCMUT_Report_Template - Reference/`, chọn file chính `report.tex` và trình biên dịch **pdfLaTeX**. Không cần tải `latex-toolchain/` hoặc `build/`. Giữ các hình và `architecture.pdf` trong đúng thư mục tương đối.
