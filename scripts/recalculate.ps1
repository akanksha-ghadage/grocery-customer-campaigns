# Opens the workbooks in Excel, recalculates and saves them, so phones and previews show the numbers too.
# Needs Windows with Excel. Run after the two build scripts: pwsh scripts/recalculate.ps1
$reports = Join-Path (Split-Path $PSScriptRoot) 'reports'
$excel = New-Object -ComObject Excel.Application
$excel.Visible = $false
$excel.DisplayAlerts = $false
try {
    foreach ($name in 'Campaign_Model.xlsx', 'Grocery_Summary.xlsx') {
        $book = $excel.Workbooks.Open((Join-Path $reports $name))
        $excel.CalculateFull()
        $book.Save()
        $book.Close($false)
        "Recalculated $name"
    }
} finally {
    $excel.Quit()
    [void][Runtime.InteropServices.Marshal]::ReleaseComObject($excel)
}
