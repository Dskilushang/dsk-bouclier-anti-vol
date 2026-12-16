from PIL import Image, ImageDraw

S = 512
img = Image.new("RGBA", (S, S), (10, 14, 26, 255))
d = ImageDraw.Draw(img)
d.rounded_rectangle([24, 24, 488, 488], radius=110, fill=(17, 25, 45, 255))
shield = [(256, 96), (412, 152), (412, 300), (256, 432), (100, 300), (100, 152)]
d.polygon(shield, fill=(56, 132, 255, 255))
inner = [(256, 140), (376, 184), (376, 296), (256, 392), (136, 296), (136, 184)]
d.polygon(inner, fill=(30, 80, 180, 255))
d.ellipse([224, 212, 288, 276], fill=(255, 255, 255, 255))
d.polygon([(238, 266), (274, 266), (288, 342), (224, 342)], fill=(255, 255, 255, 255))
img.save("icon-512.png")
img.resize((192, 192), Image.LANCZOS).save("icon-192.png")
print("icons ok")
