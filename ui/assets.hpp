#pragma once
#include <filesystem>
#include <string>
namespace athena {
inline std::string asset_directory = ATHENA_ASSET_DIR;
inline void locate_assets(const char *executable) {
    std::error_code ec;
    auto path = std::filesystem::weakly_canonical(executable, ec);
    if (ec)
        return;
    auto resources = path.parent_path().parent_path() / "Resources/ui";
    if (std::filesystem::exists(resources / "documents/shell.rml"))
        asset_directory = resources.string();
}
} // namespace athena
