import os
import asyncio
import subprocess
import tempfile
from typing import List, Optional
from fastapi import UploadFile
from pdf2image import convert_from_bytes
from bson.objectid import ObjectId
import time
from app.core.logging import logger
from app.core.config import settings
from app.common.unoconverter import unoconverter
from PIL import Image, ImageSequence
import io


def _sync_get_pdf_page_count(pdf_bytes: bytes) -> int:
    """Synchronous helper to get PDF page count using pdfinfo.

    This function performs blocking I/O and must be run in a thread pool.
    """
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(pdf_bytes)
        tmp_path = tmp.name
    try:
        result = subprocess.run(
            ["pdfinfo", tmp_path], capture_output=True, text=True, timeout=10
        )
        if result.returncode == 0:
            for line in result.stdout.split("\n"):
                if line.startswith("Pages:"):
                    return int(line.split(":")[1].strip())
        # 如果pdfinfo失败，返回默认值（例如1）
        logger.warning(f"pdfinfo failed: {result.stderr}")
        return 1
    except (ValueError, IndexError) as e:
        logger.error(f"Error parsing PDF page count: {e}")
        return 1
    except (subprocess.TimeoutExpired, FileNotFoundError) as e:
        logger.error(f"PDF info command failed: {e}")
        return 1
    except (OSError, IOError) as e:
        logger.error(f"File system error getting PDF page count: {e}")
        return 1
    except Exception:
        logger.exception("Unexpected error getting PDF page count")
        return 1
    finally:
        os.unlink(tmp_path)


async def get_pdf_page_count(pdf_bytes: bytes) -> int:
    """Get PDF page count without blocking the event loop.

    Uses asyncio.to_thread to offload blocking subprocess and file I/O.
    """
    return await asyncio.to_thread(_sync_get_pdf_page_count, pdf_bytes)


async def save_file_to_minio(username: str, uploadfile: UploadFile) -> tuple[str, str]:
    """Save uploaded file to local filesystem (MinIO-compatible metadata contract).

    Returns:
        Tuple (minio_filename, minio_url) where minio_url is the relative path
        under EXTERNAL_DATA_ROOT, matching existing local filesystem semantics.
    """
    if uploadfile.filename is None:
        raise ValueError("Upload file has no filename")

    ext = os.path.splitext(uploadfile.filename)[1]
    base_name = os.path.splitext(os.path.basename(uploadfile.filename))[0]
    unique_name = f"{username}_{base_name}_{ObjectId()}{ext}"

    data_root = (settings.external_data_root or "").strip()
    if not data_root:
        raise RuntimeError(
            "EXTERNAL_DATA_ROOT is not configured and no default backend/data directory was discovered. "
            "Set EXTERNAL_DATA_ROOT to a directory containing pdfs/."
        )

    pdfs_dir = os.path.join(data_root, "pdfs")
    os.makedirs(pdfs_dir, exist_ok=True)

    file_path = os.path.join(pdfs_dir, unique_name)
    content = await uploadfile.read()

    def _write_file() -> None:
        with open(file_path, "wb") as f:
            f.write(content)

    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _write_file)

    relative_path = f"pdfs/{unique_name}"
    return unique_name, relative_path


async def convert_file_to_images(
    file_content: bytes,
    file_name: Optional[str] = None,
    handle_all_frames: bool = False,
) -> List[io.BytesIO]:
    """支持多格式文件转换的图片生成函数，可选择处理动图的所有帧

    Args:
        file_content: 二进制文件内容
        file_name: 文件名（包含点，如.docx）
        handle_all_frames: 是否处理动图的所有帧（True=所有帧，False=仅第一帧）

    Returns:
        List[BytesIO]: 包含图片数据的字节流列表
    """
    start_time = time.time()
    # PDF转换超时设置（秒）- 大型PDF可能需要更长时间
    pdf_conversion_timeout = 600  # 10分钟
    file_extension = file_name.split(".")[-1].lower() if file_name else ""

    # 定义支持的图片格式（不包括svg）
    image_extensions = [
        "jpg",
        "jpeg",
        "png",
        "gif",
        "bmp",
        "webp",
        "ico",
        "tiff",
        "tif",
        "dib",
        "jfif",
        "pjpeg",
        "pjp",
    ]

    # 检查文件类型决定处理方式
    if file_extension in image_extensions:
        # 直接处理图片文件
        logger.info(f"Processing image file directly: {file_extension}")
        try:
            images = []

            # Wrap blocking PIL Image.open in run_in_executor
            def _process_image(content):
                """Sync helper to process image file."""
                img = Image.open(io.BytesIO(content))
                processed_images = []
                # 处理多帧图片（如GIF, TIFF, WEBP等）
                if getattr(img, "is_animated", False) and handle_all_frames:
                    for frame in ImageSequence.Iterator(img):
                        # 转换为RGB并调整大小
                        frame = frame.convert("RGB")
                        frame = resize_image_to_a4(frame)
                        processed_images.append(frame.copy())
                else:
                    # 单帧图片处理（包括动图的第一帧）
                    if img.mode in ("RGBA", "P", "LA", "CMYK"):
                        img = img.convert("RGB")
                    img = resize_image_to_a4(img)
                    processed_images.append(img.copy())
                img.close()
                return processed_images

            loop = asyncio.get_running_loop()
            images = await loop.run_in_executor(None, _process_image, file_content)

            logger.debug(f"Processed {len(images)} frames from image")

        except (ValueError, IOError, OSError) as e:
            logger.error(f"Image processing error: {str(e)}")
            raise RuntimeError(f"Image processing failed: {str(e)}")
        except Exception as e:
            logger.exception("Unexpected error processing image")
            raise RuntimeError(f"Unexpected image processing error: {str(e)}")

    elif file_extension == "pdf":
        # 直接处理PDF文件
        logger.info("Processing PDF directly")
        # PDF转换超时设置（秒）- 大型PDF可能需要更长时间
        # pdf_conversion_timeout已经在函数开头定义

        # 根据PDF页数自适应调整DPI，避免内存不足，但确保不低于150 DPI
        try:
            page_count = await get_pdf_page_count(file_content)
            logger.info(f"PDF page count: {page_count}")
            # 自适应DPI调整策略 - 确保不低于150 DPI
            base_dpi = int(settings.embedding_image_dpi)  # 默认200
            if page_count > 50:
                effective_dpi = 150  # 50页以上使用150 DPI (最低限制)
            else:
                effective_dpi = base_dpi  # 50页以下使用默认DPI (200)
            logger.info(
                f"Using DPI: {effective_dpi} (base: {base_dpi}) for {page_count} pages"
            )
        except (ValueError, TypeError) as e:
            logger.warning(f"Failed to parse PDF page count, using default DPI: {e}")
            effective_dpi = max(150, int(settings.embedding_image_dpi))
        except Exception as e:
            logger.warning(
                f"Unexpected error getting PDF page count, using default DPI: {e}"
            )
            effective_dpi = max(150, int(settings.embedding_image_dpi))

        try:
            # 在单独的线程中运行convert_from_bytes以避免阻塞事件循环
            images = await asyncio.wait_for(
                asyncio.to_thread(
                    convert_from_bytes,
                    file_content,
                    dpi=effective_dpi,
                    timeout=pdf_conversion_timeout,  # 传递给pdf2image的内部超时
                    thread_count=1,  # 限制线程数，减少内存使用
                ),
                timeout=pdf_conversion_timeout,
            )
            # 记录转换后的图像信息
            if images:
                total_pixels_sum = 0
                for i, img in enumerate(images[:3]):  # 只记录前3页避免日志过多
                    w, h = img.size
                    total_pixels = w * h
                    total_pixels_sum += total_pixels
                    logger.info(
                        f"Page {i + 1}: {w}x{h} ({total_pixels} pixels, {total_pixels / 1e6:.2f}MP)"
                    )
                if len(images) > 3:
                    logger.info(f"... and {len(images) - 3} more pages")
                avg_pixels = total_pixels_sum / min(3, len(images))
                logger.info(
                    f"Average pixels per page: {avg_pixels:.0f} ({avg_pixels / 1e6:.2f}MP)"
                )
        except asyncio.TimeoutError:
            logger.error(
                f"PDF conversion timed out after {pdf_conversion_timeout} seconds"
            )
            raise RuntimeError(
                f"PDF conversion timed out after {pdf_conversion_timeout} seconds"
            )
        except (ValueError, IOError, OSError) as e:
            logger.error(f"PDF conversion error: {e}")
            raise RuntimeError(f"PDF conversion failed: {e}")
        except Exception as e:
            logger.exception("Unexpected error in PDF conversion")
            raise RuntimeError(f"Unexpected PDF conversion error: {e}")

    elif file_extension:  # 其他格式（含svg）
        # 通过 unoserver 转换
        logger.info(f"Converting {file_extension} file via unoserver")
        try:
            pdf_content = await unoconverter.async_convert(
                file_content, output_format="pdf", input_format=file_extension
            )
            # 根据PDF页数自适应调整DPI，避免内存不足，但确保不低于150 DPI
            try:
                page_count = await get_pdf_page_count(pdf_content)
                logger.info(f"Converted PDF page count: {page_count}")
                # 自适应DPI调整策略 - 确保不低于150 DPI
                base_dpi = int(settings.embedding_image_dpi)  # 默认200
                if page_count > 50:
                    effective_dpi = 150  # 50页以上使用150 DPI (最低限制)
                else:
                    effective_dpi = base_dpi  # 50页以下使用默认DPI (200)
                logger.info(
                    f"Using DPI: {effective_dpi} (base: {base_dpi}) for {page_count} pages"
                )
            except (ValueError, TypeError) as e:
                logger.warning(
                    f"Failed to parse converted PDF page count, using default DPI: {e}"
                )
                effective_dpi = max(150, int(settings.embedding_image_dpi))
            except Exception as e:
                logger.warning(
                    f"Unexpected error getting converted PDF page count, using default DPI: {e}"
                )
                effective_dpi = max(150, int(settings.embedding_image_dpi))

            try:
                # 在单独的线程中运行convert_from_bytes以避免阻塞事件循环
                images = await asyncio.wait_for(
                    asyncio.to_thread(
                        convert_from_bytes,
                        pdf_content,
                        dpi=effective_dpi,
                        timeout=pdf_conversion_timeout,  # 传递给pdf2image的内部超时
                        thread_count=1,  # 限制线程数，减少内存使用
                    ),
                    timeout=pdf_conversion_timeout,
                )
                # 记录转换后的图像信息
                if images:
                    total_pixels_sum = 0
                    for i, img in enumerate(images[:3]):  # 只记录前3页避免日志过多
                        w, h = img.size
                        total_pixels = w * h
                        total_pixels_sum += total_pixels
                        logger.info(
                            f"Converted page {i + 1}: {w}x{h} ({total_pixels} pixels, {total_pixels / 1e6:.2f}MP)"
                        )
                    if len(images) > 3:
                        logger.info(f"... and {len(images) - 3} more pages")
                    avg_pixels = total_pixels_sum / min(3, len(images))
                    logger.info(
                        f"Average pixels per converted page: {avg_pixels:.0f} ({avg_pixels / 1e6:.2f}MP)"
                    )
            except asyncio.TimeoutError:
                logger.error(
                    f"PDF conversion timed out after {pdf_conversion_timeout} seconds"
                )
                raise RuntimeError(
                    f"PDF conversion timed out after {pdf_conversion_timeout} seconds"
                )
            except (ValueError, IOError, OSError) as e:
                logger.error(f"Converted PDF conversion error: {e}")
                raise RuntimeError(f"Converted PDF conversion failed: {e}")
            except Exception as e:
                logger.exception("Unexpected error in converted PDF conversion")
                raise RuntimeError(f"Unexpected converted PDF conversion error: {e}")
            logger.debug(f"Converted {len(images)} pages from {file_extension} to PDF")
        except (ValueError, RuntimeError) as e:
            # Re-raise RuntimeError and ValueError as-is
            logger.error(f"Document conversion failed: {str(e)}")
            raise
        except Exception as e:
            logger.exception("Unexpected error in document conversion")
            raise RuntimeError(f"Unexpected document conversion error: {e}")

    else:
        raise ValueError("Unsupported file type")

    # 处理图片到内存缓冲区
    images_buffer = []
    processing_start = time.time()

    try:
        for i, image in enumerate(images):
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            buffer.seek(0)
            images_buffer.append(buffer)

            # 及时清理PIL Image对象
            del image

            if (i + 1) % 10 == 0:
                logger.debug(f"Processed {i + 1} pages so far")

    except Exception as e:
        logger.error(f"Image processing failed: {str(e)}")
        # Use asyncio to close buffers without blocking event loop
        loop = asyncio.get_running_loop()
        for buf in images_buffer:
            try:
                await loop.run_in_executor(None, buf.close)
            except Exception as close_error:
                logger.warning(f"Error closing buffer: {close_error}")
        raise

    finally:
        del images  # 显式清理PIL Images列表

    total_time = time.time() - start_time
    processing_time = time.time() - processing_start
    logger.info(
        f"Successfully converted file to {len(images_buffer)} images | "
        f"Total: {total_time:.2f}s | Processing: {processing_time:.2f}s"
    )
    return images_buffer


def resize_image_to_a4(image: Image.Image) -> Image.Image:
    """调整图片尺寸，长边不超过A4长度（100dpi下1169像素）且不超过处理器最大像素限制"""
    # 计算A4尺寸（100dpi: 8.27x11.69英寸）
    base_dpi = int(settings.embedding_image_dpi)
    max_dimension = int(11.69 * base_dpi)  # 100dpi: 11.69*100 ≈ 1169

    # 处理器最大像素限制 (来自ColQwen2.5处理器配置)
    PROCESSOR_MAX_PIXELS = 602112  # 来自preprocessor_config.json的max_pixels

    # 获取原始尺寸
    width, height = image.size
    total_pixels = width * height

    # 记录原始尺寸
    logger.debug(
        f"Image before resize: {width}x{height} ({total_pixels} pixels, {total_pixels / 1e6:.2f}MP)"
    )

    # 首先检查是否超过处理器最大像素限制
    if total_pixels > PROCESSOR_MAX_PIXELS:
        logger.info(
            f"Image exceeds processor max pixels ({total_pixels} > {PROCESSOR_MAX_PIXELS}), resizing..."
        )
        # 计算缩放比例以匹配最大像素数
        scale_factor = (PROCESSOR_MAX_PIXELS / total_pixels) ** 0.5
        new_width = int(width * scale_factor)
        new_height = int(height * scale_factor)
        new_total_pixels = new_width * new_height
        logger.info(
            f"Resized to fit processor limits: {new_width}x{new_height} ({new_total_pixels} pixels, {new_total_pixels / 1e6:.2f}MP)"
        )
        image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)
        width, height = image.size
        total_pixels = width * height

    # 检查是否需要根据A4尺寸调整
    if max(width, height) <= max_dimension:
        logger.debug(
            f"Image within A4 limits: max dimension {max(width, height)} <= {max_dimension}"
        )
        return image

    # 计算新尺寸（保持宽高比）
    if width > height:
        new_width = max_dimension
        new_height = int(height * (max_dimension / width))
    else:
        new_height = max_dimension
        new_width = int(width * (max_dimension / height))

    new_total_pixels = new_width * new_height
    logger.info(
        f"Resizing image to A4 limits: {new_width}x{new_height} ({new_total_pixels} pixels, {new_total_pixels / 1e6:.2f}MP)"
    )

    # 使用高质量滤波器调整大小
    return image.resize((new_width, new_height), Image.Resampling.LANCZOS)
