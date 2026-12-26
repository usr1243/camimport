// Zeichnet das CamImport-Symbol (SD-Karte mit Pfeil) als PNG. Aufruf: osascript -l JavaScript make_icon.js <ausgabe.png>
ObjC.import('Cocoa');
function run(argv) {
  var S = 1024;
  var img = $.NSImage.alloc.initWithSize($.NSMakeSize(S, S));
  img.lockFocus;
  var col = function (r, g, b) { return $.NSColor.colorWithSRGBRedGreenBlueAlpha(r, g, b, 1); };
  var bg = $.NSBezierPath.bezierPathWithRoundedRectXRadiusYRadius($.NSMakeRect(40, 40, 944, 944), 215, 215);
  var grad = $.NSGradient.alloc.initWithStartingColorEndingColor(col(0.22, 0.66, 1.0), col(0.09, 0.34, 0.86));
  grad.drawInBezierPathAngle(bg, -55);

  // SD-Karte (weiß) mit abgeschrägter Ecke oben rechts
  var card = $.NSBezierPath.bezierPath;
  card.moveToPoint($.NSMakePoint(322, 226));
  card.lineToPoint($.NSMakePoint(702, 226));
  card.lineToPoint($.NSMakePoint(702, 650));
  card.lineToPoint($.NSMakePoint(570, 798));
  card.lineToPoint($.NSMakePoint(322, 798));
  card.closePath;
  card.lineJoinStyle = $.NSLineJoinStyleRound;
  card.lineWidth = 36;
  $.NSColor.whiteColor.set;
  card.fill;
  card.stroke;

  var blue = col(0.11, 0.38, 0.88);
  blue.set;
  // Kontakte oben
  [388, 462, 536].forEach(function (x) {
    var p = $.NSBezierPath.bezierPath;
    p.moveToPoint($.NSMakePoint(x, 690));
    p.lineToPoint($.NSMakePoint(x, 750));
    p.lineWidth = 30;
    p.lineCapStyle = $.NSLineCapStyleRound;
    p.stroke;
  });
  // Pfeil nach unten
  var a = $.NSBezierPath.bezierPath;
  a.moveToPoint($.NSMakePoint(512, 590));
  a.lineToPoint($.NSMakePoint(512, 372));
  a.moveToPoint($.NSMakePoint(420, 462));
  a.lineToPoint($.NSMakePoint(512, 366));
  a.lineToPoint($.NSMakePoint(604, 462));
  a.lineWidth = 50;
  a.lineCapStyle = $.NSLineCapStyleRound;
  a.lineJoinStyle = $.NSLineJoinStyleRound;
  a.stroke;

  img.unlockFocus;
  var rep = $.NSBitmapImageRep.alloc.initWithData(img.TIFFRepresentation);
  var png = rep.representationUsingTypeProperties($.NSBitmapImageFileTypePNG, $());
  png.writeToFileAtomically(argv[0], true);
}
