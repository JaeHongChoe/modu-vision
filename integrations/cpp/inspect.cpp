// C++17 + libcurl. The caller persists the request ID with the physical part.
// stdout is the API decision JSON on success and a local REVIEW record on failure.
#include <curl/curl.h>
#include <cstdlib>
#include <iomanip>
#include <sstream>
#include <nlohmann/json.hpp>
#include <openssl/sha.h>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <iterator>
#include <memory>
#include <regex>
#include <string>

static size_t collect(char *data, size_t size, size_t count, void *output) {
    auto &body = *static_cast<std::string *>(output);
    const size_t bytes = size * count;
    if (bytes > 8 * 1024 * 1024 - body.size()) return 0;
    try { body.append(data, bytes); } catch (...) { return 0; }
    return bytes;
}

static int review() {
    std::cout << R"({"verdict":"재검","reasons":["inspection_failed"],"regions":[],"decisionId":null})" << '\n';
    return 1;
}

#ifdef _WIN32
int wmain(int argc, wchar_t **args) {
    if (argc != 4) return review();
    const auto url = std::filesystem::path(args[1]).u8string();
    const auto request = std::filesystem::path(args[3]).u8string();
    const char *argv[] = {nullptr, url.c_str(), nullptr, request.c_str()};
    const std::filesystem::path photo(args[2]);
#else
int main(int argc, char **argv) {
    if (argc != 4) return review();
    const std::filesystem::path photo(argv[2]);
#endif
    const char *key = std::getenv("MODU_LINE_KEY");
    if (!key || std::string(key).find_first_of("\r\n") != std::string::npos ||
        !std::regex_match(argv[3], std::regex("[A-Za-z0-9._:-]{1,128}"))) return review();
    std::ifstream file(photo, std::ios::binary);
    if (!file) return review();
    const std::string image((std::istreambuf_iterator<char>(file)), {});
    if (file.bad() || image.empty()) return review();
    std::unique_ptr<CURL, decltype(&curl_easy_cleanup)> curl(curl_easy_init(), curl_easy_cleanup);
    if (!curl) return review();
    auto handle = curl.get();
    std::unique_ptr<curl_mime, decltype(&curl_mime_free)> form(curl_mime_init(handle), curl_mime_free);
    if (!form) return review();
    auto part = curl_mime_addpart(form.get());
    if (!part || curl_mime_name(part, "file") || curl_mime_filename(part, "image.jpg") ||
        curl_mime_data(part, image.data(), image.size())) return review();
    auto first = curl_slist_append(nullptr, (std::string("Authorization: Bearer ") + key).c_str());
    if (!first) return review();
    std::unique_ptr<curl_slist, decltype(&curl_slist_free_all)> headers(first, curl_slist_free_all);
    if (!curl_slist_append(first, (std::string("Idempotency-Key: ") + argv[3]).c_str())) return review();
    unsigned char digest[SHA256_DIGEST_LENGTH];
    if (!SHA256(reinterpret_cast<const unsigned char *>(image.data()), image.size(), digest)) return review();
    std::ostringstream hex;
    for (auto byte : digest) hex << std::hex << std::setw(2) << std::setfill('0') << unsigned(byte);
    std::string response;
    if (curl_easy_setopt(handle, CURLOPT_URL, argv[1]) ||
        curl_easy_setopt(handle, CURLOPT_PROTOCOLS, CURLPROTO_HTTP | CURLPROTO_HTTPS) ||
        curl_easy_setopt(handle, CURLOPT_HTTPHEADER, headers.get()) ||
        curl_easy_setopt(handle, CURLOPT_MIMEPOST, form.get()) ||
        curl_easy_setopt(handle, CURLOPT_TIMEOUT_MS, 8000L) ||
        curl_easy_setopt(handle, CURLOPT_WRITEFUNCTION, collect) ||
        curl_easy_setopt(handle, CURLOPT_WRITEDATA, &response)) return review();
#ifdef _WIN32
    if (auto ca = _wgetenv(L"MODU_LINE_CA")) {
        std::ifstream pem(std::filesystem::path(ca), std::ios::binary);
        std::string bytes((std::istreambuf_iterator<char>(pem)), {});
        if (pem.bad() || bytes.empty()) return review();
        curl_blob blob{bytes.data(), bytes.size(), CURL_BLOB_COPY};
        if (curl_easy_setopt(handle, CURLOPT_CAINFO_BLOB, &blob)) return review();
    }
#else
    if (auto ca = std::getenv("MODU_LINE_CA"))
        if (curl_easy_setopt(handle, CURLOPT_CAINFO, ca)) return review();
#endif
    for (int attempt = 0; attempt < 2; ++attempt) {
        response.clear();
        auto rc = curl_easy_perform(handle);
        long status = 0;
        if (curl_easy_getinfo(handle, CURLINFO_RESPONSE_CODE, &status)) return review();
        if (rc == CURLE_OK && status == 200) {
            const auto item = nlohmann::json::parse(response, nullptr, false);
            if (!item.is_object() || !item.contains("verdict") ||
                !(item["verdict"] == "합격" || item["verdict"] == "불합격" || item["verdict"] == "재검") ||
                !item.contains("photoHash") || item["photoHash"] != hex.str() ||
                !item.contains("decisionId") || !item["decisionId"].is_string() ||
                !std::regex_match(item["decisionId"].get<std::string>(), std::regex("[0-9a-f]{32}")) ||
                !item.contains("reasons") || !item["reasons"].is_array() ||
                !item.contains("regions") || !item["regions"].is_array()) return review();
            for (const auto &reason : item["reasons"]) if (!reason.is_string()) return review();
            for (const auto &region : item["regions"]) if (!region.is_object()) return review();
            std::cout << response << '\n';
            return 0;
        }
        if (rc == CURLE_OK && status != 429 && status != 502 && status != 503 && status != 504) break;
    }
    return review();
}
