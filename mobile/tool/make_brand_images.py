"""Makes the launcher icon and splash images from assets/brand/logo.png (M16).

logo.png is 1024 x 806 with a transparent background, so the launcher icon
needs padding to a square. Run from mobile/ after the logo changes:

    python tool/make_brand_images.py

then `dart run flutter_launcher_icons` and `dart run flutter_native_splash:create`.
Needs Pillow (pip install pillow); used only by developers, not by the app.
"""

from pathlib import Path

from PIL import Image

BRAND = Path("assets/brand")


def centered(logo: Image.Image, canvas: int, fit: int, background) -> Image.Image:
    """The logo scaled to fit a `fit` x `fit` box, centred on a square canvas."""
    scale = fit / max(logo.size)
    size = (round(logo.width * scale), round(logo.height * scale))
    image = Image.new("RGBA", (canvas, canvas), background)
    resized = logo.resize(size, Image.LANCZOS)
    image.alpha_composite(resized, ((canvas - size[0]) // 2, (canvas - size[1]) // 2))
    return image


def main() -> None:
    logo = Image.open(BRAND / "logo.png").convert("RGBA")
    white = (255, 255, 255, 255)
    clear = (0, 0, 0, 0)
    # Legacy icon: the logo on white, with a margin.
    centered(logo, 1024, 760, white).save(BRAND / "icon.png")
    # Adaptive icon foreground: Android shows only the middle 66 %, so the
    # logo stays inside 60 %.
    centered(logo, 1024, 614, clear).save(BRAND / "icon_foreground.png")
    # Android 12+ splash: 1152 x 1152, the logo inside the 768 px circle.
    centered(logo, 1152, 640, clear).save(BRAND / "splash_android12.png")


if __name__ == "__main__":
    main()
