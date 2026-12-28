$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Foundation,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]
$null=[Windows.Storage.Streams.DataWriter,Windows.Storage.Streams,ContentType=WindowsRuntime]
$method=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.IsGenericMethodDefinition -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'} | Select-Object -First 1
function Wait-WinRt($op,$type){
 $task=$method.MakeGenericMethod($type).Invoke($null,@($op))
 return $task.GetAwaiter().GetResult()
}
$engine=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if(!$engine){throw 'No Windows OCR language installed'}
while($line=[Console]::ReadLine()){
 $stream=[Windows.Storage.Streams.InMemoryRandomAccessStream]::new()
 $writer=[Windows.Storage.Streams.DataWriter]::new($stream)
 $writer.WriteBytes([Convert]::FromBase64String($line))
 $null=Wait-WinRt $writer.StoreAsync() ([uint32])
 $null=$writer.DetachStream()
 $stream.Seek(0)
 $decoder=Wait-WinRt ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
 $bitmap=Wait-WinRt $decoder.GetSoftwareBitmapAsync() ([Windows.Graphics.Imaging.SoftwareBitmap])
 $r=Wait-WinRt $engine.RecognizeAsync($bitmap) ([Windows.Media.Ocr.OcrResult])
 $words=foreach($row in $r.Lines){
  foreach($word in $row.Words){
   $b=$word.BoundingRect
   ,@($word.Text,$b.X,$b.Y,$b.Width,$b.Height)
  }
 }
 [Console]::WriteLine((ConvertTo-Json -InputObject @($words) -Compress -Depth 4))
 $bitmap.Dispose()
 $stream.Dispose()
}
