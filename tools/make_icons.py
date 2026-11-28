"""Regenerates the application icons (run from the repository root, offscreen)."""
import math
import struct
from PySide6.QtGui import QGuiApplication, QImage, QPainter, QColor, QPen, QPainterPath, QLinearGradient
from PySide6.QtCore import Qt, QRectF
app = QGuiApplication([])
def draw(n):
    im = QImage(n, n, QImage.Format.Format_ARGB32); im.fill(Qt.GlobalColor.transparent)
    p = QPainter(im); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.scale(n/256, n/256)
    g = QLinearGradient(0,0,256,256); g.setColorAt(0,QColor("#1b2a52")); g.setColorAt(1,QColor("#0b0e14"))
    p.setBrush(g); p.setPen(QPen(QColor("#7c6cf2"),6)); p.drawRoundedRect(QRectF(6,6,244,244),52,52)
    p.setPen(QPen(QColor(124,108,242,60),2))
    for v in range(48,240,40): p.drawLine(24,v,232,v)
    path = QPainterPath(); path.moveTo(22,128)
    for x in range(22,235,3):
        env = math.exp(-((x-128)/44)**2)
        path.lineTo(x, 128 - 88*env*math.sin((x-128)/8.0))
    pen = QPen(QColor("#5aa9ff"),9); pen.setCapStyle(Qt.PenCapStyle.RoundCap); pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen); p.setBrush(Qt.BrushStyle.NoBrush); p.drawPath(path); p.end(); return im
assert draw(512).save("assets/icons/seismograph.png")
for n in (16,32,48,64,128,256): assert draw(n).save(f"assets/icons/seismograph-{n}.png")
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
blobs=[]
for n in (16,32,48,64,128,256):
    ba=QByteArray(); b=QBuffer(ba); b.open(QIODevice.OpenModeFlag.WriteOnly); draw(n).save(b,"PNG"); blobs.append((n,bytes(ba.data())))
off=6+16*len(blobs); head=struct.pack("<HHH",0,1,len(blobs)); body=b""
for n,d in blobs:
    head+=struct.pack("<BBBBHHII",n%256,n%256,0,0,1,32,len(d),off); off+=len(d); body+=d
open("assets/icons/seismograph.ico","wb").write(head+body)
