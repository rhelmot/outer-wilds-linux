#include "hlslcc.h"
#include "smolv.h"

#include <fstream>
#include <iostream>
#include <iterator>
#include <string>
#include <vector>

namespace {
class Diagnostics : public HLSLccReflection {
    void OnDiagnostics(const std::string& message, int line, bool error) override {
        std::cerr << (error ? "error" : "warning") << ':' << line << ": " << message << '\n';
    }
};

bool save(const std::string& path, const char* data, std::size_t size) {
    std::ofstream stream(path, std::ios::binary);
    stream.write(data, static_cast<std::streamsize>(size));
    return stream.good();
}
}

int main(int argc, char** argv) {
    if (argc < 4 || argc % 2 != 0) {
        std::cerr << "Usage: unify-shaderc translate|encode|decode INPUT OUTPUT [INPUT OUTPUT ...]\n";
        return 2;
    }
    const std::string mode = argv[1];
    if (mode == "encode" || mode == "decode") {
        for (int i = 2; i < argc; i += 2) {
            std::ifstream stream(argv[i], std::ios::binary);
            if (!stream)
                return 1;
            const std::vector<unsigned char> source((std::istreambuf_iterator<char>(stream)), {});
            smolv::ByteArray output;
            bool success;
            if (mode == "encode") {
                success = smolv::Encode(source.data(), source.size(), output, 0);
            } else {
                output.resize(smolv::GetDecodedBufferSize(source.data(), source.size()));
                success = !output.empty() && smolv::Decode(source.data(), source.size(), output.data(), output.size());
            }
            if (!success || !save(argv[i + 1], reinterpret_cast<const char*>(output.data()), output.size()))
                return 1;
        }
        return 0;
    }
    if (mode != "translate")
        return 2;
    GLSLCrossDependencyData bindings;
    bindings.SetupGLSLResourceBindingSlotsIndices();
    bindings.ui32ProgramStages = PS_FLAG_VERTEX_SHADER | PS_FLAG_PIXEL_SHADER;
    for (int i = 3; i < argc; i += 2) {
        const std::string path = argv[i];
        if (path.size() >= 5 && path.substr(path.size() - 5) == ".geom")
            bindings.ui32ProgramStages |= PS_FLAG_GEOMETRY_SHADER;
    }
    const unsigned flags = HLSLCC_FLAG_VULKAN_BINDINGS | HLSLCC_FLAG_UNIFORM_BUFFER_OBJECT
        | HLSLCC_FLAG_UNIFORM_BUFFER_OBJECT_WITH_INSTANCE_NAME | HLSLCC_FLAG_KEEP_VARYING_LOCATIONS;
    for (int i = 2; i < argc; i += 2) {
        GLSLShader output{};
        GlExtensions extensions{};
        HLSLccSamplerPrecisionInfo precision;
        Diagnostics diagnostics;
        if (!TranslateHLSLFromFile(argv[i], flags, LANG_440, &extensions, &bindings, precision, diagnostics, &output)
            || !save(argv[i + 1], output.sourceCode.data(), output.sourceCode.size()))
            return 1;
    }
}
