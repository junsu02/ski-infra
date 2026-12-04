package skiinfra.api.job;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.api.Test;

class TokensTest {

	@Test
	void tokensAreLongRandomAndUrlSafe() {
		String a = Tokens.newToken();
		String b = Tokens.newToken();
		assertThat(a).hasSize(43).matches("[A-Za-z0-9_-]+"); // 32바이트 = base64url 43자
		assertThat(a).isNotEqualTo(b);
	}

	@Test
	void hashIsSha256Hex() {
		// FIPS 180-2 표준 시험값
		assertThat(Tokens.hash("abc")).isEqualTo("ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
	}

	@Test
	void matchesOnlyTheSameToken() {
		String token = Tokens.newToken();
		String hash = Tokens.hash(token);
		assertThat(Tokens.matches(token, hash)).isTrue();
		assertThat(Tokens.matches(token + "x", hash)).isFalse();
		assertThat(Tokens.matches(null, hash)).isFalse();
		assertThat(Tokens.matches("", hash)).isFalse();
	}

}
