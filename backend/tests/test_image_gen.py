"""Tests for image generation service: intent detection, prompt extraction."""

import pytest

from app.services.image_gen import extract_image_prompt, is_image_generation_request


class TestIsImageGenRequest:
    def test_generate_image_prefix(self):
        assert is_image_generation_request("generate an image of a sunset") is True

    def test_create_image_prefix(self):
        assert is_image_generation_request("create an image of a cat") is True

    def test_draw_prefix(self):
        assert is_image_generation_request("draw a landscape") is True

    def test_paint_prefix(self):
        assert is_image_generation_request("paint a mountain scene") is True

    def test_imagine_prefix(self):
        assert is_image_generation_request("/imagine a futuristic city") is True

    def test_verb_noun_combination(self):
        assert is_image_generation_request("can you generate a picture of a dog?") is True

    def test_make_image(self):
        assert is_image_generation_request("make me an image of a robot") is True

    def test_normal_text_not_detected(self):
        assert is_image_generation_request("hello, how are you?") is False

    def test_explain_image_not_detected(self):
        assert is_image_generation_request("explain about this image") is False

    def test_image_word_alone_not_detected(self):
        assert is_image_generation_request("what is in this image?") is False

    def test_case_insensitive(self):
        assert is_image_generation_request("GENERATE AN IMAGE of a sunset") is True

    def test_design_illustration(self):
        assert is_image_generation_request("design an illustration of a spaceship") is True

    def test_want_image(self):
        assert is_image_generation_request("i want a image of tom and jerry playing in the park") is True

    def test_need_picture(self):
        assert is_image_generation_request("i need a picture of a sunset") is True

    def test_give_me_image(self):
        assert is_image_generation_request("give me an image of a cat") is True

    def test_show_me_photo(self):
        assert is_image_generation_request("show me a photo of mountains") is True


class TestExtractImagePrompt:
    def test_strips_generate_prefix(self):
        result = extract_image_prompt("generate an image of a sunset over the ocean")
        assert result == "a sunset over the ocean"

    def test_strips_create_prefix(self):
        result = extract_image_prompt("create an image of a cat playing piano")
        assert result == "a cat playing piano"

    def test_strips_draw_prefix(self):
        result = extract_image_prompt("draw a beautiful landscape")
        assert result == "a beautiful landscape"

    def test_strips_imagine_prefix(self):
        result = extract_image_prompt("/imagine a futuristic city at night")
        assert result == "a futuristic city at night"

    def test_strips_paint_prefix(self):
        result = extract_image_prompt("paint a mountain with snow")
        assert result == "a mountain with snow"

    def test_no_prefix_returns_full(self):
        result = extract_image_prompt("a sunset over mountains with birds flying")
        assert result == "a sunset over mountains with birds flying"

    def test_case_insensitive_stripping(self):
        result = extract_image_prompt("Generate Image of a robot in space")
        assert result == "a robot in space"

    def test_strips_whitespace(self):
        result = extract_image_prompt("  generate an image of   hello  ")
        assert result == "hello"
